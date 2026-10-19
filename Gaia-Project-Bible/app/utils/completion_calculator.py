"""Completion calculation utilities."""

from typing import Dict, Any, List
from app.schemas import get_schema_for_category, get_fields_for_tab


def calculate_completion(
    category_prefix: str,
    fields: Dict[str, Any]
) -> float:
    """Calculate overall completion percentage for an entity.

    Args:
        category_prefix: The entity's category (CHAR_, LOC_, PROP_, etc.)
        fields: Dict of fields organized by tab number

    Returns:
        Completion percentage as float 0.0-1.0
    """
    schema = get_schema_for_category(category_prefix)
    if not schema:
        return 0.0
    
    total_fields = 0
    filled_fields = 0
    
    for tab_num, tab_info in schema.get("tabs", {}).items():
        tab_fields = tab_info.get("fields", [])
        total_fields += len(tab_fields)
        
        # Check which fields are filled
        tab_data = fields.get(str(tab_num), {})
        for field_name in tab_fields:
            field_data = tab_data.get(field_name, {})
            value = field_data.get("field_value") or field_data.get("field_value_json")
            if value:
                filled_fields += 1
    
    if total_fields == 0:
        return 0.0
    
    return filled_fields / total_fields


def calculate_tab_completion(
    category_prefix: str,
    tab_number: int,
    tab_fields: Dict[str, Any]
) -> Dict[str, Any]:
    """Calculate completion for a specific tab.
    
    Args:
        category_prefix: The entity's category
        tab_number: The tab number
        tab_fields: Dict of field data for this tab
    
    Returns:
        Dict with 'complete' bool and 'percent' float
    """
    expected_fields = get_fields_for_tab(category_prefix, tab_number)
    if not expected_fields:
        return {"complete": False, "percent": 0.0}
    
    filled = 0
    for field_name in expected_fields:
        field_data = tab_fields.get(field_name, {})
        value = field_data.get("field_value") or field_data.get("field_value_json")
        if value:
            filled += 1
    
    percent = filled / len(expected_fields)
    
    return {
        "complete": percent >= 1.0,
        "percent": percent
    }


def get_empty_fields(
    category_prefix: str,
    fields: Dict[str, Any]
) -> List[str]:
    """Get list of empty field paths.
    
    Returns:
        List of field paths like "2.backstory", "3.appearance"
    """
    schema = get_schema_for_category(category_prefix)
    if not schema:
        return []
    
    empty = []
    
    for tab_num, tab_info in schema.get("tabs", {}).items():
        tab_fields = tab_info.get("fields", [])
        tab_data = fields.get(str(tab_num), {})
        
        for field_name in tab_fields:
            field_data = tab_data.get(field_name, {})
            value = field_data.get("field_value") or field_data.get("field_value_json")
            if not value:
                empty.append(f"{tab_num}.{field_name}")
    
    return empty

