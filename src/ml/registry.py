import os
import pickle

class ModelRegistry:
    """Registry for persisting and loading ML models."""
    
    def __init__(self, registry_dir: str = "models_dir"):
        self.registry_dir = registry_dir
        if not os.path.exists(self.registry_dir):
            os.makedirs(self.registry_dir, exist_ok=True)
            
    def save_model(self, model, name: str, version: str = "latest"):
        """Save a model to the registry."""
        filename = f"{name}_{version}.pkl"
        filepath = os.path.join(self.registry_dir, filename)
        with open(filepath, 'wb') as f:
            pickle.dump(model, f)
        return filepath
        
    def load_model(self, name: str, version: str = "latest"):
        """Load a model from the registry."""
        filename = f"{name}_{version}.pkl"
        filepath = os.path.join(self.registry_dir, filename)
        if not os.path.exists(filepath):
            return None
        with open(filepath, 'rb') as f:
            model = pickle.load(f)
        return model
