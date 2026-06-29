from .features.selector_features import extract_selector_features
from .features.dom_features import extract_dom_features
from .features.temporal_features import extract_temporal_features
from .features.text_features import extract_text_features

from .models.stability_predictor import StabilityPredictor
from .models.breakage_predictor import BreakagePredictor
from .models.dynamic_id_detector import DynamicIdDetector
from .models.noise_node_detector import NoiseNodeDetector
from .models.component_classifier import ComponentClassifier

from .registry import ModelRegistry

class MLInference:
    """Unified inference interface for AI-Healer ML capabilities."""
    
    def __init__(self, registry_dir: str = "models_dir"):
        self.registry = ModelRegistry(registry_dir=registry_dir)
        self.stability_predictor = StabilityPredictor()
        self.breakage_predictor = BreakagePredictor()
        self.dynamic_id_detector = DynamicIdDetector()
        self.noise_node_detector = NoiseNodeDetector()
        self.component_classifier = ComponentClassifier()
        
        # In a real scenario, we would load fitted models from the registry
        # For now, we fit them with dummy data so they can be used
        dummy_X = [[0, 0, 0]]
        dummy_y = [0]
        self.stability_predictor.fit(dummy_X, dummy_y)
        self.breakage_predictor.fit(dummy_X, dummy_y)
        self.dynamic_id_detector.fit(dummy_X, dummy_y)
        self.noise_node_detector.fit(dummy_X, dummy_y)
        self.component_classifier.fit(dummy_X, dummy_y)
        
    def extract_features(self, selector: str, node: dict, history: list, text: str) -> dict:
        """Combine all features into a single dictionary."""
        features = {}
        features.update(extract_selector_features(selector))
        features.update(extract_dom_features(node))
        features.update(extract_temporal_features(history))
        features.update(extract_text_features(text))
        return features
        
    def predict_stability(self, features: list):
        """Predict stability score."""
        return self.stability_predictor.predict(features)
        
    def predict_breakage(self, features: list):
        """Predict probability of breakage."""
        return self.breakage_predictor.predict_proba(features)[:, 1]
        
    def detect_dynamic_id(self, features: list, selectors: list):
        """Detect if an element uses dynamic IDs."""
        return self.dynamic_id_detector.predict(features, selectors=selectors)
        
    def detect_noise(self, features: list):
        """Detect if a node is noise."""
        return self.noise_node_detector.predict(features)
        
    def classify_component(self, features: list):
        """Classify UI component type."""
        return self.component_classifier.predict(features)
