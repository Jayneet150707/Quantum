"""
Vertex AI Client for Quantum Financial Platform
Handles ML model training, deployment, and inference
"""

import asyncio
import logging
from typing import List, Dict, Any, Optional, Union, Tuple
from dataclasses import dataclass
from datetime import datetime
import json
import os

from google.cloud import aiplatform
from google.cloud.aiplatform import gapic
from google.cloud import storage
from google.auth import default
import pandas as pd
import numpy as np
from tenacity import retry, stop_after_attempt, wait_exponential

from .exceptions import VertexAIError, ModelTrainingError, ModelDeploymentError
from .config import VertexAIConfig

logger = logging.getLogger(__name__)


@dataclass
class ModelMetadata:
    """Metadata for a trained model"""
    model_id: str
    model_name: str
    model_type: str
    version: str
    accuracy: float
    created_at: datetime
    endpoint_id: Optional[str] = None
    status: str = "TRAINING"


@dataclass
class PredictionResult:
    """Result from model prediction"""
    predictions: List[Dict[str, Any]]
    model_id: str
    confidence_scores: Optional[List[float]] = None
    explanation: Optional[Dict[str, Any]] = None


@dataclass
class TrainingJob:
    """Training job information"""
    job_id: str
    job_name: str
    model_type: str
    status: str
    created_at: datetime
    completed_at: Optional[datetime] = None
    metrics: Optional[Dict[str, float]] = None


class VertexAIClient:
    """Client for Google Vertex AI operations"""
    
    def __init__(self, config: VertexAIConfig):
        self.config = config
        self.client: Optional[gapic.ModelServiceClient] = None
        self.prediction_client: Optional[gapic.PredictionServiceClient] = None
        self.pipeline_client: Optional[gapic.PipelineServiceClient] = None
        self.job_client: Optional[gapic.JobServiceClient] = None
        self.gcs_client: Optional[storage.Client] = None
        self._setup_clients()
    
    def _setup_clients(self):
        """Initialize Vertex AI clients"""
        try:
            credentials, project = default()
            
            # Initialize Vertex AI
            aiplatform.init(
                project=self.config.project_id,
                location=self.config.location,
                credentials=credentials
            )
            
            # Initialize various Vertex AI clients
            self.client = gapic.ModelServiceClient(credentials=credentials)
            self.prediction_client = gapic.PredictionServiceClient(credentials=credentials)
            self.pipeline_client = gapic.PipelineServiceClient(credentials=credentials)
            self.job_client = gapic.JobServiceClient(credentials=credentials)
            
            # Initialize GCS client for data storage
            self.gcs_client = storage.Client(
                project=self.config.project_id,
                credentials=credentials
            )
            
            logger.info("Vertex AI clients initialized successfully")
            
        except Exception as e:
            logger.error(f"Failed to initialize Vertex AI clients: {e}")
            raise VertexAIError(f"Client initialization failed: {e}")
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=4, max=10)
    )
    async def create_custom_training_job(
        self,
        job_name: str,
        model_type: str,
        training_data_uri: str,
        validation_data_uri: Optional[str] = None,
        hyperparameters: Dict[str, Any] = None
    ) -> TrainingJob:
        """Create a custom training job"""
        try:
            # Define training job specification
            job_spec = {
                "display_name": job_name,
                "job_spec": {
                    "worker_pool_specs": [
                        {
                            "machine_spec": {
                                "machine_type": self.config.training_machine_type,
                                "accelerator_type": self.config.accelerator_type,
                                "accelerator_count": self.config.accelerator_count
                            },
                            "replica_count": 1,
                            "container_spec": {
                                "image_uri": self._get_training_image_uri(model_type),
                                "args": self._build_training_args(
                                    training_data_uri, 
                                    validation_data_uri, 
                                    hyperparameters
                                )
                            }
                        }
                    ]
                }
            }
            
            # Create the training job
            parent = f"projects/{self.config.project_id}/locations/{self.config.location}"
            
            operation = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: self.job_client.create_custom_job(
                    parent=parent,
                    custom_job=job_spec
                )
            )
            
            job_id = operation.name.split('/')[-1]
            
            training_job = TrainingJob(
                job_id=job_id,
                job_name=job_name,
                model_type=model_type,
                status="RUNNING",
                created_at=datetime.utcnow()
            )
            
            logger.info(f"Created training job {job_name} with ID {job_id}")
            return training_job
            
        except Exception as e:
            logger.error(f"Failed to create training job: {e}")
            raise ModelTrainingError(f"Training job creation failed: {e}")
    
    def _get_training_image_uri(self, model_type: str) -> str:
        """Get the appropriate training container image URI"""
        image_mapping = {
            "credit_risk": f"gcr.io/{self.config.project_id}/credit-risk-trainer:latest",
            "fraud_detection": f"gcr.io/{self.config.project_id}/fraud-detection-trainer:latest",
            "income_prediction": f"gcr.io/{self.config.project_id}/income-prediction-trainer:latest",
            "default": "gcr.io/cloud-aiplatform/training/sklearn-cpu.1-0:latest"
        }
        return image_mapping.get(model_type, image_mapping["default"])
    
    def _build_training_args(
        self, 
        training_data_uri: str, 
        validation_data_uri: Optional[str], 
        hyperparameters: Dict[str, Any]
    ) -> List[str]:
        """Build training arguments"""
        args = [
            "--training_data_uri", training_data_uri,
            "--model_output_uri", f"gs://{self.config.model_bucket}/models/"
        ]
        
        if validation_data_uri:
            args.extend(["--validation_data_uri", validation_data_uri])
        
        if hyperparameters:
            for key, value in hyperparameters.items():
                args.extend([f"--{key}", str(value)])
        
        return args
    
    async def get_training_job_status(self, job_id: str) -> TrainingJob:
        """Get the status of a training job"""
        try:
            job_name = f"projects/{self.config.project_id}/locations/{self.config.location}/customJobs/{job_id}"
            
            job = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: self.job_client.get_custom_job(name=job_name)
            )
            
            # Extract metrics if available
            metrics = {}
            if hasattr(job, 'job_spec') and hasattr(job.job_spec, 'base_output_directory'):
                # Try to read metrics from output directory
                metrics = await self._read_training_metrics(job.job_spec.base_output_directory)
            
            training_job = TrainingJob(
                job_id=job_id,
                job_name=job.display_name,
                model_type="unknown",  # Would need to be stored separately
                status=job.state.name,
                created_at=job.create_time,
                completed_at=job.end_time if job.end_time else None,
                metrics=metrics
            )
            
            return training_job
            
        except Exception as e:
            logger.error(f"Failed to get training job status: {e}")
            raise ModelTrainingError(f"Job status retrieval failed: {e}")
    
    async def _read_training_metrics(self, output_directory: str) -> Dict[str, float]:
        """Read training metrics from GCS output directory"""
        try:
            # Parse GCS path
            if not output_directory.startswith("gs://"):
                return {}
            
            path_parts = output_directory[5:].split("/", 1)
            bucket_name = path_parts[0]
            prefix = path_parts[1] if len(path_parts) > 1 else ""
            
            bucket = self.gcs_client.bucket(bucket_name)
            
            # Look for metrics file
            metrics_blob = bucket.blob(f"{prefix}/metrics.json")
            
            if metrics_blob.exists():
                metrics_data = json.loads(metrics_blob.download_as_text())
                return metrics_data
            
            return {}
            
        except Exception as e:
            logger.warning(f"Failed to read training metrics: {e}")
            return {}
    
    async def deploy_model(
        self,
        model_name: str,
        model_uri: str,
        endpoint_name: Optional[str] = None,
        machine_type: str = "n1-standard-2",
        min_replica_count: int = 1,
        max_replica_count: int = 3
    ) -> str:
        """Deploy a trained model to an endpoint"""
        try:
            # Upload model to Vertex AI Model Registry
            model = aiplatform.Model.upload(
                display_name=model_name,
                artifact_uri=model_uri,
                serving_container_image_uri=self._get_serving_image_uri(),
                sync=True
            )
            
            # Create or get endpoint
            if endpoint_name:
                try:
                    endpoint = aiplatform.Endpoint.list(
                        filter=f'display_name="{endpoint_name}"'
                    )[0]
                except IndexError:
                    endpoint = aiplatform.Endpoint.create(
                        display_name=endpoint_name,
                        sync=True
                    )
            else:
                endpoint = aiplatform.Endpoint.create(
                    display_name=f"{model_name}-endpoint",
                    sync=True
                )
            
            # Deploy model to endpoint
            await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: model.deploy(
                    endpoint=endpoint,
                    deployed_model_display_name=f"{model_name}-deployment",
                    machine_type=machine_type,
                    min_replica_count=min_replica_count,
                    max_replica_count=max_replica_count,
                    sync=True
                )
            )
            
            logger.info(f"Deployed model {model_name} to endpoint {endpoint.display_name}")
            return endpoint.resource_name
            
        except Exception as e:
            logger.error(f"Failed to deploy model: {e}")
            raise ModelDeploymentError(f"Model deployment failed: {e}")
    
    def _get_serving_image_uri(self) -> str:
        """Get the serving container image URI"""
        return "gcr.io/cloud-aiplatform/prediction/sklearn-cpu.1-0:latest"
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=8)
    )
    async def predict(
        self,
        endpoint_id: str,
        instances: List[Dict[str, Any]],
        parameters: Optional[Dict[str, Any]] = None
    ) -> PredictionResult:
        """Make predictions using a deployed model"""
        try:
            endpoint_name = f"projects/{self.config.project_id}/locations/{self.config.location}/endpoints/{endpoint_id}"
            
            # Prepare prediction request
            request = {
                "endpoint": endpoint_name,
                "instances": instances
            }
            
            if parameters:
                request["parameters"] = parameters
            
            # Make prediction
            response = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: self.prediction_client.predict(**request)
            )
            
            # Extract predictions and confidence scores
            predictions = []
            confidence_scores = []
            
            for prediction in response.predictions:
                if isinstance(prediction, dict):
                    predictions.append(prediction)
                    # Extract confidence if available
                    if "confidence" in prediction:
                        confidence_scores.append(prediction["confidence"])
                else:
                    predictions.append({"value": prediction})
            
            result = PredictionResult(
                predictions=predictions,
                model_id=endpoint_id,
                confidence_scores=confidence_scores if confidence_scores else None
            )
            
            logger.debug(f"Made {len(predictions)} predictions using endpoint {endpoint_id}")
            return result
            
        except Exception as e:
            logger.error(f"Failed to make predictions: {e}")
            raise VertexAIError(f"Prediction failed: {e}")
    
    async def batch_predict(
        self,
        model_name: str,
        input_data_uri: str,
        output_data_uri: str,
        instances_format: str = "jsonl"
    ) -> str:
        """Run batch prediction job"""
        try:
            # Create batch prediction job
            job_name = f"{model_name}-batch-{int(datetime.utcnow().timestamp())}"
            
            job_spec = {
                "display_name": job_name,
                "model": f"projects/{self.config.project_id}/locations/{self.config.location}/models/{model_name}",
                "input_config": {
                    "instances_format": instances_format,
                    "gcs_source": {"uris": [input_data_uri]}
                },
                "output_config": {
                    "predictions_format": "jsonl",
                    "gcs_destination": {"output_uri_prefix": output_data_uri}
                }
            }
            
            parent = f"projects/{self.config.project_id}/locations/{self.config.location}"
            
            operation = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: self.job_client.create_batch_prediction_job(
                    parent=parent,
                    batch_prediction_job=job_spec
                )
            )
            
            job_id = operation.name.split('/')[-1]
            
            logger.info(f"Created batch prediction job {job_name} with ID {job_id}")
            return job_id
            
        except Exception as e:
            logger.error(f"Failed to create batch prediction job: {e}")
            raise VertexAIError(f"Batch prediction failed: {e}")
    
    async def list_models(self) -> List[ModelMetadata]:
        """List all models in the project"""
        try:
            parent = f"projects/{self.config.project_id}/locations/{self.config.location}"
            
            models = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: list(self.client.list_models(parent=parent))
            )
            
            model_list = []
            for model in models:
                metadata = ModelMetadata(
                    model_id=model.name.split('/')[-1],
                    model_name=model.display_name,
                    model_type="unknown",  # Would need additional metadata
                    version=model.version_id if hasattr(model, 'version_id') else "1",
                    accuracy=0.0,  # Would need to extract from model metadata
                    created_at=model.create_time,
                    status="DEPLOYED" if model.deployed_models else "UNDEPLOYED"
                )
                model_list.append(metadata)
            
            logger.info(f"Retrieved {len(model_list)} models")
            return model_list
            
        except Exception as e:
            logger.error(f"Failed to list models: {e}")
            raise VertexAIError(f"Model listing failed: {e}")
    
    async def delete_model(self, model_id: str) -> bool:
        """Delete a model"""
        try:
            model_name = f"projects/{self.config.project_id}/locations/{self.config.location}/models/{model_id}"
            
            operation = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: self.client.delete_model(name=model_name)
            )
            
            # Wait for operation to complete
            await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: operation.result()
            )
            
            logger.info(f"Deleted model {model_id}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to delete model {model_id}: {e}")
            raise VertexAIError(f"Model deletion failed: {e}")
    
    async def get_model_evaluation(self, model_id: str) -> Dict[str, Any]:
        """Get model evaluation metrics"""
        try:
            model_name = f"projects/{self.config.project_id}/locations/{self.config.location}/models/{model_id}"
            
            evaluations = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: list(self.client.list_model_evaluations(parent=model_name))
            )
            
            if not evaluations:
                return {}
            
            # Get the latest evaluation
            latest_eval = evaluations[0]
            
            # Extract metrics
            metrics = {}
            if hasattr(latest_eval, 'metrics'):
                for metric_name, metric_value in latest_eval.metrics.items():
                    metrics[metric_name] = float(metric_value)
            
            return {
                'evaluation_id': latest_eval.name.split('/')[-1],
                'metrics': metrics,
                'created_at': latest_eval.create_time.isoformat() if latest_eval.create_time else None
            }
            
        except Exception as e:
            logger.error(f"Failed to get model evaluation: {e}")
            raise VertexAIError(f"Model evaluation retrieval failed: {e}")
    
    async def close(self):
        """Close clients and cleanup resources"""
        try:
            # Close clients if they have close methods
            if hasattr(self.client, 'close'):
                self.client.close()
            if hasattr(self.prediction_client, 'close'):
                self.prediction_client.close()
            if hasattr(self.pipeline_client, 'close'):
                self.pipeline_client.close()
            if hasattr(self.job_client, 'close'):
                self.job_client.close()
            
            logger.info("Vertex AI client closed successfully")
        except Exception as e:
            logger.error(f"Error closing Vertex AI client: {e}")


# Example usage and testing
async def main():
    """Example usage of VertexAIClient"""
    from .config import VertexAIConfig
    
    config = VertexAIConfig()
    client = VertexAIClient(config)
    
    try:
        # List existing models
        models = await client.list_models()
        print(f"Found {len(models)} models")
        
        for model in models[:3]:  # Show first 3 models
            print(f"- {model.model_name} ({model.model_id}): {model.status}")
        
        # Example prediction (if you have a deployed model)
        # instances = [{"feature1": 1.0, "feature2": 2.0}]
        # result = await client.predict("your-endpoint-id", instances)
        # print(f"Predictions: {result.predictions}")
        
    except Exception as e:
        print(f"Error: {e}")
    
    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
