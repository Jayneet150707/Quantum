"""
Metrics collection for Agent Fabric
"""

import time
from typing import Dict, Any, List
from collections import defaultdict, deque
from datetime import datetime
import threading


class AgentMetrics:
    """Metrics collector for agent operations"""
    
    def __init__(self):
        self._counters: Dict[str, int] = defaultdict(int)
        self._histograms: Dict[str, deque] = defaultdict(lambda: deque(maxlen=1000))
        self._gauges: Dict[str, float] = {}
        self._lock = threading.Lock()
    
    def increment_counter(self, name: str, value: int = 1):
        """Increment a counter metric"""
        with self._lock:
            self._counters[name] += value
    
    def record_histogram(self, name: str, value: float):
        """Record a histogram value"""
        with self._lock:
            self._histograms[name].append(value)
    
    def set_gauge(self, name: str, value: float):
        """Set a gauge value"""
        with self._lock:
            self._gauges[name] = value
    
    def get_counter(self, name: str) -> int:
        """Get counter value"""
        with self._lock:
            return self._counters.get(name, 0)
    
    def get_histogram_stats(self, name: str) -> Dict[str, float]:
        """Get histogram statistics"""
        with self._lock:
            values = list(self._histograms.get(name, []))
            
            if not values:
                return {"count": 0, "min": 0, "max": 0, "avg": 0, "p95": 0, "p99": 0}
            
            values.sort()
            count = len(values)
            
            return {
                "count": count,
                "min": values[0],
                "max": values[-1],
                "avg": sum(values) / count,
                "p95": values[int(count * 0.95)] if count > 0 else 0,
                "p99": values[int(count * 0.99)] if count > 0 else 0
            }
    
    def get_gauge(self, name: str) -> float:
        """Get gauge value"""
        with self._lock:
            return self._gauges.get(name, 0.0)
    
    def get_metrics(self, prefix: str = None) -> Dict[str, Any]:
        """Get all metrics, optionally filtered by prefix"""
        with self._lock:
            result = {
                "counters": {},
                "histograms": {},
                "gauges": {},
                "timestamp": datetime.utcnow().isoformat()
            }
            
            # Filter by prefix if provided
            def should_include(name: str) -> bool:
                return prefix is None or name.startswith(prefix)
            
            # Add counters
            for name, value in self._counters.items():
                if should_include(name):
                    result["counters"][name] = value
            
            # Add histograms
            for name in self._histograms.keys():
                if should_include(name):
                    result["histograms"][name] = self.get_histogram_stats(name)
            
            # Add gauges
            for name, value in self._gauges.items():
                if should_include(name):
                    result["gauges"][name] = value
            
            return result
    
    def reset_metrics(self):
        """Reset all metrics"""
        with self._lock:
            self._counters.clear()
            self._histograms.clear()
            self._gauges.clear()


# Global metrics instance
_global_metrics = AgentMetrics()


def get_global_metrics() -> AgentMetrics:
    """Get the global metrics instance"""
    return _global_metrics
