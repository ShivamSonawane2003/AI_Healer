import json
import re
from typing import Any, Dict, Optional

class LLMParser:
    @staticmethod
    def extract_json(text: str) -> Optional[Dict[str, Any]]:
        """Extracts and parses the first JSON block found in the text."""
        # Look for markdown JSON blocks
        match = re.search(r"```json\s*(\{.*?\})\s*```", text, re.DOTALL | re.IGNORECASE)
        if match:
            json_str = match.group(1)
        else:
            # Fallback to finding the first { and last }
            start = text.find("{")
            end = text.rfind("}")
            if start != -1 and end != -1 and end > start:
                json_str = text[start : end + 1]
            else:
                return None

        try:
            return json.loads(json_str)
        except json.JSONDecodeError:
            return None

    @staticmethod
    def extract_code_block(text: str, language: str = "") -> Optional[str]:
        """Extracts code from markdown code blocks."""
        pattern = rf"```{language}\s*(.*?)\s*```" if language else r"```\w*\s*(.*?)\s*```"
        match = re.search(pattern, text, re.DOTALL | re.IGNORECASE)
        if match:
            return match.group(1).strip()
        
        # Fallback to general code block if specific language not found
        if language:
            match = re.search(r"```\w*\s*(.*?)\s*```", text, re.DOTALL)
            if match:
                return match.group(1).strip()
                
        return None
