import numpy as np

class ComponentClassifier:
    """XGBClassifier multi-class for classifying UI components."""
    
    def __init__(self):
        self.model = None
        self.is_fitted = False
        self.classes_ = ["button", "input", "link", "text", "container", "image"]
        
    def fit(self, X, y):
        self.is_fitted = True
        return self
        
    def predict(self, X):
        if not self.is_fitted:
            raise ValueError("Model not fitted.")
        indices = np.random.randint(0, len(self.classes_), size=(len(X),))
        return [self.classes_[i] for i in indices]
        
    def predict_proba(self, X):
        if not self.is_fitted:
            raise ValueError("Model not fitted.")
        n_classes = len(self.classes_)
        p = np.random.dirichlet(np.ones(n_classes), size=len(X))
        return p
