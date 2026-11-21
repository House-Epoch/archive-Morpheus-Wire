-- World Bible Builder Database Schema
-- Migration 004: Functions and Triggers

-- ============================================
-- UPDATED_AT TRIGGER FUNCTION
-- ============================================
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Apply to projects
CREATE TRIGGER update_projects_updated_at
    BEFORE UPDATE ON gaia_bible_projects
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- Apply to entities
CREATE TRIGGER update_entities_updated_at
    BEFORE UPDATE ON gaia_bible_entities
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- Apply to fields
CREATE TRIGGER update_fields_updated_at
    BEFORE UPDATE ON gaia_bible_entity_fields
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- ============================================
-- ENTITY COUNT UPDATE FUNCTION
-- ============================================
CREATE OR REPLACE FUNCTION update_project_entity_count()
RETURNS TRIGGER AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        UPDATE gaia_bible_projects
        SET entity_count = entity_count + 1
        WHERE id = NEW.project_id;
        RETURN NEW;
    ELSIF TG_OP = 'DELETE' THEN
        UPDATE gaia_bible_projects
        SET entity_count = entity_count - 1
        WHERE id = OLD.project_id;
        RETURN OLD;
    END IF;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER update_entity_count
    AFTER INSERT OR DELETE ON gaia_bible_entities
    FOR EACH ROW
    EXECUTE FUNCTION update_project_entity_count();

-- ============================================
-- COMPLETION CALCULATION FUNCTION
-- ============================================
CREATE OR REPLACE FUNCTION calculate_entity_completion(p_entity_id UUID)
RETURNS DECIMAL AS $$
DECLARE
    total_fields INTEGER;
    filled_fields INTEGER;
BEGIN
    SELECT COUNT(*) INTO total_fields
    FROM gaia_bible_entity_fields
    WHERE entity_id = p_entity_id;
    
    IF total_fields = 0 THEN
        RETURN 0.00;
    END IF;
    
    SELECT COUNT(*) INTO filled_fields
    FROM gaia_bible_entity_fields
    WHERE entity_id = p_entity_id
    AND (field_value IS NOT NULL OR field_value_json IS NOT NULL);
    
    RETURN ROUND((filled_fields::DECIMAL / total_fields::DECIMAL) * 100, 2);
END;
$$ LANGUAGE plpgsql;

-- ============================================
-- PROJECT COMPLETION CALCULATION
-- ============================================
CREATE OR REPLACE FUNCTION calculate_project_completion(p_project_id UUID)
RETURNS DECIMAL AS $$
DECLARE
    avg_completion DECIMAL;
BEGIN
    SELECT COALESCE(AVG(completion_percent), 0) INTO avg_completion
    FROM gaia_bible_entities
    WHERE project_id = p_project_id;
    
    RETURN ROUND(avg_completion, 2);
END;
$$ LANGUAGE plpgsql;

-- ============================================
-- GET RELATED ENTITIES FUNCTION
-- ============================================
CREATE OR REPLACE FUNCTION get_related_entities(p_entity_id UUID)
RETURNS TABLE (
    entity_id UUID,
    tag VARCHAR,
    name VARCHAR,
    relationship_type VARCHAR,
    direction VARCHAR
) AS $$
BEGIN
    RETURN QUERY
    SELECT 
        r.target_entity_id as entity_id,
        e.tag,
        e.name,
        r.relationship_type,
        'outgoing'::VARCHAR as direction
    FROM gaia_bible_entity_relationships r
    JOIN gaia_bible_entities e ON e.id = r.target_entity_id
    WHERE r.source_entity_id = p_entity_id
    
    UNION ALL
    
    SELECT 
        r.source_entity_id as entity_id,
        e.tag,
        e.name,
        r.relationship_type,
        'incoming'::VARCHAR as direction
    FROM gaia_bible_entity_relationships r
    JOIN gaia_bible_entities e ON e.id = r.source_entity_id
    WHERE r.target_entity_id = p_entity_id
    AND r.bidirectional = TRUE;
END;
$$ LANGUAGE plpgsql;

-- ============================================
-- SEARCH ENTITIES FUNCTION
-- ============================================
CREATE OR REPLACE FUNCTION search_entities(
    p_project_id UUID,
    p_search_term TEXT
)
RETURNS TABLE (
    id UUID,
    tag VARCHAR,
    name VARCHAR,
    category_prefix VARCHAR,
    status VARCHAR,
    match_type VARCHAR
) AS $$
BEGIN
    RETURN QUERY
    SELECT 
        e.id,
        e.tag,
        e.name,
        e.category_prefix,
        e.status,
        CASE 
            WHEN e.name ILIKE p_search_term || '%' THEN 'name_prefix'
            WHEN e.tag ILIKE '%' || p_search_term || '%' THEN 'tag_match'
            WHEN e.name ILIKE '%' || p_search_term || '%' THEN 'name_contains'
            ELSE 'field_match'
        END as match_type
    FROM gaia_bible_entities e
    WHERE e.project_id = p_project_id
    AND (
        e.name ILIKE '%' || p_search_term || '%'
        OR e.tag ILIKE '%' || p_search_term || '%'
        OR EXISTS (
            SELECT 1 FROM gaia_bible_entity_fields f
            WHERE f.entity_id = e.id
            AND f.field_value ILIKE '%' || p_search_term || '%'
        )
    )
    ORDER BY 
        CASE 
            WHEN e.name ILIKE p_search_term || '%' THEN 1
            WHEN e.tag ILIKE '%' || p_search_term || '%' THEN 2
            ELSE 3
        END,
        e.name;
END;
$$ LANGUAGE plpgsql;

