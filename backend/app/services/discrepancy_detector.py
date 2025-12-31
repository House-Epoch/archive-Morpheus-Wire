"""
Discrepancy Detector

Compares frame analysis against references and detects inconsistencies.
Implements the comparison logic for character, prop, and environment attributes.
"""

from typing import Optional
from uuid import uuid4

from ..models.entities import ReferenceSheet, CharacterAttributes, PropAttributes
from ..models.analysis import Discrepancy, DiscrepancyType, SeverityLevel


class DiscrepancyDetector:
    """
    Detects discrepancies between frame analysis and reference sheets.
    
    Comparison categories:
    1. Character attributes (hair, costume, accessories)
    2. Prop attributes (color, position, condition)
    3. Environment (lighting, background)
    4. Position (relative positions)
    """
    
    # Severity mapping for different attribute types
    SEVERITY_MAP = {
        'hair_color': SeverityLevel.CRITICAL,
        'hair_style': SeverityLevel.HIGH,
        'eye_color': SeverityLevel.HIGH,
        'costume_description': SeverityLevel.HIGH,
        'accessories': SeverityLevel.MEDIUM,
        'distinguishing_features': SeverityLevel.CRITICAL,
        'color': SeverityLevel.HIGH,
        'material': SeverityLevel.MEDIUM,
        'position': SeverityLevel.MEDIUM,
        'lighting': SeverityLevel.LOW,
        'background': SeverityLevel.LOW,
    }
    
    def __init__(self):
        self.references: dict[str, ReferenceSheet] = {}
    
    def load_references(self, references: list[ReferenceSheet]) -> None:
        """Load reference sheets for comparison."""
        self.references = {ref.entity_id: ref for ref in references}
    
    def detect_discrepancies(
        self,
        frame_id: str,
        detected_entities: dict[str, dict],
        source: str = 'reference'
    ) -> list[Discrepancy]:
        """
        Detect discrepancies between detected entities and references.
        
        Args:
            frame_id: ID of the frame being analyzed
            detected_entities: Dict of entity_id -> detected attributes
            source: Source of comparison ('reference', 'neighbor', 'script')
        
        Returns:
            List of detected discrepancies
        """
        discrepancies = []
        
        for entity_id, detected_attrs in detected_entities.items():
            if entity_id not in self.references:
                continue
            
            ref = self.references[entity_id]
            ref_attrs = ref.attributes
            
            if ref_attrs is None:
                continue
            
            # Convert to dict if needed
            if hasattr(ref_attrs, 'model_dump'):
                ref_attrs = ref_attrs.model_dump()
            
            # Compare each attribute
            for attr_name, expected_value in ref_attrs.items():
                if expected_value is None:
                    continue
                
                actual_value = detected_attrs.get(attr_name)
                if actual_value is None:
                    continue
                
                # Check for mismatch
                if not self._values_match(expected_value, actual_value):
                    severity = self.SEVERITY_MAP.get(attr_name, SeverityLevel.MEDIUM)
                    disc_type = self._get_discrepancy_type(ref.entity_type)
                    
                    discrepancies.append(Discrepancy(
                        id=str(uuid4()),
                        frame_id=frame_id,
                        entity_id=entity_id,
                        discrepancy_type=disc_type,
                        severity=severity,
                        description=f"{attr_name} mismatch: expected '{expected_value}', found '{actual_value}'",
                        expected_value=str(expected_value),
                        actual_value=str(actual_value),
                        source=source,
                        confidence=0.85
                    ))
        
        return discrepancies
    
    def detect_missing_entities(
        self,
        frame_id: str,
        expected_entities: list[str],
        detected_entities: list[str]
    ) -> list[Discrepancy]:
        """Detect entities that should be present but are missing."""
        discrepancies = []
        
        for entity_id in expected_entities:
            if entity_id not in detected_entities:
                ref = self.references.get(entity_id)
                entity_type = ref.entity_type if ref else 'unknown'
                
                discrepancies.append(Discrepancy(
                    id=str(uuid4()),
                    frame_id=frame_id,
                    entity_id=entity_id,
                    discrepancy_type=self._get_discrepancy_type(entity_type),
                    severity=SeverityLevel.CRITICAL,
                    description=f"Expected entity '{entity_id}' not detected in frame",
                    expected_value='present',
                    actual_value='missing',
                    source='script',
                    confidence=0.9
                ))
        
        return discrepancies
    
    def _values_match(self, expected: any, actual: any) -> bool:
        """Check if two values match (with fuzzy matching for strings)."""
        if isinstance(expected, str) and isinstance(actual, str):
            # Normalize and compare
            exp_norm = expected.lower().strip()
            act_norm = actual.lower().strip()
            
            # Exact match
            if exp_norm == act_norm:
                return True
            
            # Check if one contains the other
            if exp_norm in act_norm or act_norm in exp_norm:
                return True
            
            return False
        
        if isinstance(expected, list) and isinstance(actual, list):
            # Check if lists have significant overlap
            exp_set = set(str(x).lower() for x in expected)
            act_set = set(str(x).lower() for x in actual)
            overlap = len(exp_set & act_set)
            return overlap >= len(exp_set) * 0.7
        
        return expected == actual
    
    def _get_discrepancy_type(self, entity_type: str) -> DiscrepancyType:
        """Map entity type to discrepancy type."""
        mapping = {
            'character': DiscrepancyType.CHARACTER,
            'prop': DiscrepancyType.PROPS,
            'location': DiscrepancyType.ENVIRONMENT,
        }
        return mapping.get(entity_type, DiscrepancyType.CHARACTER)

