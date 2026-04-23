-- ═══════════════════════════════════════════════════════════════════════════
-- MORPHEUS SCRIPTS - EMOTIONAL LIBRARY SEED DATA
-- Version: 1.0.0
-- Description: Core emotional vocabulary for story generation
-- ═══════════════════════════════════════════════════════════════════════════

-- Clear existing data
DELETE FROM morpheus_emotional_library;

-- ═══════════════════════════════════════════════════════════════════════════
-- HIGH POSITIVE QUADRANT (High Arousal, Positive Valence)
-- ═══════════════════════════════════════════════════════════════════════════

INSERT INTO morpheus_emotional_library (point_id, emotion_name, valence, arousal, synonyms, narrative_uses, transitions, display_color, quadrant) VALUES
('ECSTATIC', 'Ecstatic', 0.95, 0.95, ARRAY['overjoyed', 'euphoric', 'elated', 'rapturous'], ARRAY['victory moments', 'reunion scenes', 'breakthrough revelations'], ARRAY['JOYFUL', 'TRIUMPHANT', 'GRATEFUL'], '#FFD700', 'high_positive'),
('TRIUMPHANT', 'Triumphant', 0.85, 0.90, ARRAY['victorious', 'conquering', 'winning', 'prevailing'], ARRAY['battle victories', 'competition wins', 'overcoming obstacles'], ARRAY['PROUD', 'ECSTATIC', 'CONFIDENT'], '#FFA500', 'high_positive'),
('EXCITED', 'Excited', 0.80, 0.85, ARRAY['thrilled', 'exhilarated', 'animated', 'energized'], ARRAY['adventure beginnings', 'discovery scenes', 'anticipation building'], ARRAY['EAGER', 'JOYFUL', 'HOPEFUL'], '#FF6347', 'high_positive'),
('PASSIONATE', 'Passionate', 0.75, 0.88, ARRAY['fervent', 'ardent', 'intense', 'fiery'], ARRAY['romantic peaks', 'creative inspiration', 'cause commitment'], ARRAY['LOVING', 'DETERMINED', 'INSPIRED'], '#FF1493', 'high_positive'),
('INSPIRED', 'Inspired', 0.82, 0.75, ARRAY['motivated', 'moved', 'uplifted', 'awakened'], ARRAY['mentor moments', 'artistic revelation', 'vision clarity'], ARRAY['HOPEFUL', 'DETERMINED', 'CREATIVE'], '#FFB6C1', 'high_positive'),
('JOYFUL', 'Joyful', 0.90, 0.70, ARRAY['happy', 'delighted', 'gleeful', 'cheerful'], ARRAY['celebration scenes', 'reunion moments', 'success aftermath'], ARRAY['CONTENT', 'GRATEFUL', 'LOVING'], '#FFFF00', 'high_positive'),
('PROUD', 'Proud', 0.70, 0.65, ARRAY['accomplished', 'self-satisfied', 'honored', 'dignified'], ARRAY['achievement recognition', 'growth realization', 'standing for beliefs'], ARRAY['CONFIDENT', 'GRATEFUL', 'CONTENT'], '#DAA520', 'high_positive'),
('CONFIDENT', 'Confident', 0.65, 0.60, ARRAY['assured', 'self-possessed', 'bold', 'certain'], ARRAY['before major action', 'leadership moments', 'skill demonstration'], ARRAY['DETERMINED', 'PROUD', 'CALM'], '#FFC125', 'high_positive');

-- ═══════════════════════════════════════════════════════════════════════════
-- LOW POSITIVE QUADRANT (Low Arousal, Positive Valence)
-- ═══════════════════════════════════════════════════════════════════════════

INSERT INTO morpheus_emotional_library (point_id, emotion_name, valence, arousal, synonyms, narrative_uses, transitions, display_color, quadrant) VALUES
('CONTENT', 'Content', 0.70, 0.30, ARRAY['satisfied', 'fulfilled', 'at ease', 'comfortable'], ARRAY['resolution scenes', 'domestic moments', 'goal achievement'], ARRAY['PEACEFUL', 'GRATEFUL', 'HOPEFUL'], '#98FB98', 'low_positive'),
('PEACEFUL', 'Peaceful', 0.75, 0.20, ARRAY['serene', 'tranquil', 'calm', 'harmonious'], ARRAY['ending scenes', 'nature moments', 'meditation scenes'], ARRAY['CONTENT', 'REFLECTIVE', 'GRATEFUL'], '#87CEEB', 'low_positive'),
('GRATEFUL', 'Grateful', 0.80, 0.35, ARRAY['thankful', 'appreciative', 'blessed', 'indebted'], ARRAY['rescue aftermath', 'gift receiving', 'relationship appreciation'], ARRAY['LOVING', 'CONTENT', 'HOPEFUL'], '#90EE90', 'low_positive'),
('LOVING', 'Loving', 0.85, 0.45, ARRAY['affectionate', 'tender', 'devoted', 'caring'], ARRAY['intimate moments', 'family scenes', 'sacrifice motivations'], ARRAY['GRATEFUL', 'PROTECTIVE', 'CONTENT'], '#FF69B4', 'low_positive'),
('HOPEFUL', 'Hopeful', 0.65, 0.40, ARRAY['optimistic', 'expectant', 'encouraged', 'anticipating'], ARRAY['story beginnings', 'recovery scenes', 'new chapter starts'], ARRAY['EAGER', 'DETERMINED', 'CONTENT'], '#00FF7F', 'low_positive'),
('REFLECTIVE', 'Reflective', 0.55, 0.25, ARRAY['contemplative', 'thoughtful', 'introspective', 'pensive'], ARRAY['quiet moments', 'memory scenes', 'lesson learning'], ARRAY['PEACEFUL', 'NOSTALGIC', 'WISE'], '#B0C4DE', 'low_positive'),
('NOSTALGIC', 'Nostalgic', 0.50, 0.30, ARRAY['wistful', 'reminiscent', 'sentimental', 'yearning'], ARRAY['flashback scenes', 'return journeys', 'memory triggers'], ARRAY['MELANCHOLIC', 'REFLECTIVE', 'LOVING'], '#DDA0DD', 'low_positive'),
('RELIEVED', 'Relieved', 0.60, 0.35, ARRAY['unburdened', 'freed', 'released', 'reassured'], ARRAY['danger escape', 'truth revelation', 'burden lifting'], ARRAY['CONTENT', 'GRATEFUL', 'PEACEFUL'], '#7FFFD4', 'low_positive');

-- ═══════════════════════════════════════════════════════════════════════════
-- HIGH NEGATIVE QUADRANT (High Arousal, Negative Valence)
-- ═══════════════════════════════════════════════════════════════════════════

INSERT INTO morpheus_emotional_library (point_id, emotion_name, valence, arousal, synonyms, narrative_uses, transitions, display_color, quadrant) VALUES
('TERRIFIED', 'Terrified', -0.95, 0.95, ARRAY['petrified', 'horrified', 'panic-stricken', 'frozen'], ARRAY['horror peaks', 'life-threatening moments', 'nightmare scenes'], ARRAY['ANXIOUS', 'DESPERATE', 'SHOCKED'], '#8B0000', 'high_negative'),
('ENRAGED', 'Enraged', -0.90, 0.95, ARRAY['furious', 'livid', 'incensed', 'outraged'], ARRAY['betrayal discovery', 'injustice witness', 'loved one harm'], ARRAY['ANGRY', 'VENGEFUL', 'BITTER'], '#FF0000', 'high_negative'),
('DESPERATE', 'Desperate', -0.85, 0.90, ARRAY['frantic', 'hopeless', 'dire', 'at wits end'], ARRAY['time pressure scenes', 'impossible choices', 'all-is-lost moments'], ARRAY['TERRIFIED', 'ANGUISHED', 'DETERMINED'], '#DC143C', 'high_negative'),
('ANGUISHED', 'Anguished', -0.90, 0.85, ARRAY['tormented', 'wracked', 'suffering', 'devastated'], ARRAY['loss scenes', 'moral dilemmas', 'tragic revelations'], ARRAY['GRIEVING', 'DESPERATE', 'HOPELESS'], '#B22222', 'high_negative'),
('SHOCKED', 'Shocked', -0.70, 0.90, ARRAY['stunned', 'dumbfounded', 'flabbergasted', 'blindsided'], ARRAY['twist reveals', 'sudden deaths', 'betrayal moments'], ARRAY['CONFUSED', 'TERRIFIED', 'ANGRY'], '#FF4500', 'high_negative'),
('ANGRY', 'Angry', -0.75, 0.80, ARRAY['mad', 'irate', 'infuriated', 'seething'], ARRAY['confrontation scenes', 'injustice responses', 'boundary violations'], ARRAY['FRUSTRATED', 'ENRAGED', 'BITTER'], '#CD5C5C', 'high_negative'),
('ANXIOUS', 'Anxious', -0.60, 0.75, ARRAY['worried', 'nervous', 'apprehensive', 'uneasy'], ARRAY['anticipation building', 'before confrontation', 'uncertainty scenes'], ARRAY['FEARFUL', 'STRESSED', 'PARANOID'], '#FF6B6B', 'high_negative'),
('JEALOUS', 'Jealous', -0.65, 0.70, ARRAY['envious', 'covetous', 'resentful', 'possessive'], ARRAY['rivalry scenes', 'romantic triangles', 'success comparison'], ARRAY['INSECURE', 'ANGRY', 'BITTER'], '#9932CC', 'high_negative');

-- ═══════════════════════════════════════════════════════════════════════════
-- LOW NEGATIVE QUADRANT (Low Arousal, Negative Valence)
-- ═══════════════════════════════════════════════════════════════════════════

INSERT INTO morpheus_emotional_library (point_id, emotion_name, valence, arousal, synonyms, narrative_uses, transitions, display_color, quadrant) VALUES
('HOPELESS', 'Hopeless', -0.90, 0.25, ARRAY['despairing', 'defeated', 'forsaken', 'doomed'], ARRAY['dark night of soul', 'rock bottom', 'giving up moments'], ARRAY['DEPRESSED', 'NUMB', 'ANGUISHED'], '#4B0082', 'low_negative'),
('DEPRESSED', 'Depressed', -0.85, 0.20, ARRAY['dejected', 'despondent', 'downcast', 'melancholy'], ARRAY['grief aftermath', 'failure response', 'isolation scenes'], ARRAY['SAD', 'HOPELESS', 'NUMB'], '#483D8B', 'low_negative'),
('GRIEVING', 'Grieving', -0.80, 0.35, ARRAY['mourning', 'bereaved', 'lamenting', 'heartbroken'], ARRAY['death scenes', 'loss processing', 'memorial moments'], ARRAY['SAD', 'ANGUISHED', 'NUMB'], '#6A5ACD', 'low_negative'),
('SAD', 'Sad', -0.65, 0.30, ARRAY['unhappy', 'sorrowful', 'mournful', 'downhearted'], ARRAY['disappointment scenes', 'farewell moments', 'loss realization'], ARRAY['MELANCHOLIC', 'LONELY', 'GRIEVING'], '#7B68EE', 'low_negative'),
('LONELY', 'Lonely', -0.60, 0.25, ARRAY['isolated', 'abandoned', 'forsaken', 'solitary'], ARRAY['exile scenes', 'rejection aftermath', 'isolation periods'], ARRAY['SAD', 'YEARNING', 'MELANCHOLIC'], '#9370DB', 'low_negative'),
('GUILTY', 'Guilty', -0.70, 0.40, ARRAY['remorseful', 'ashamed', 'regretful', 'conscience-stricken'], ARRAY['wrongdoing aftermath', 'secret keeping', 'moral failure'], ARRAY['ASHAMED', 'REGRETFUL', 'ANXIOUS'], '#8B4513', 'low_negative'),
('ASHAMED', 'Ashamed', -0.75, 0.35, ARRAY['humiliated', 'embarrassed', 'mortified', 'disgraced'], ARRAY['public failure', 'secret exposure', 'moral failure'], ARRAY['GUILTY', 'INSECURE', 'WITHDRAWN'], '#A0522D', 'low_negative'),
('NUMB', 'Numb', -0.50, 0.10, ARRAY['detached', 'disconnected', 'hollow', 'empty'], ARRAY['trauma response', 'shock aftermath', 'overload shutdown'], ARRAY['DEPRESSED', 'CONFUSED', 'REFLECTIVE'], '#696969', 'low_negative');

-- ═══════════════════════════════════════════════════════════════════════════
-- NEUTRAL/TRANSITIONAL EMOTIONS
-- ═══════════════════════════════════════════════════════════════════════════

INSERT INTO morpheus_emotional_library (point_id, emotion_name, valence, arousal, synonyms, narrative_uses, transitions, display_color, quadrant) VALUES
('CURIOUS', 'Curious', 0.30, 0.55, ARRAY['intrigued', 'inquisitive', 'interested', 'questioning'], ARRAY['mystery introduction', 'investigation scenes', 'learning moments'], ARRAY['EAGER', 'CONFUSED', 'FASCINATED'], '#20B2AA', 'high_positive'),
('DETERMINED', 'Determined', 0.40, 0.70, ARRAY['resolved', 'committed', 'steadfast', 'unwavering'], ARRAY['before challenges', 'refusal to quit', 'mission acceptance'], ARRAY['CONFIDENT', 'FOCUSED', 'ANGRY'], '#32CD32', 'high_positive'),
('CONFUSED', 'Confused', -0.20, 0.50, ARRAY['bewildered', 'perplexed', 'baffled', 'puzzled'], ARRAY['mystery deepening', 'information overload', 'contradiction scenes'], ARRAY['CURIOUS', 'ANXIOUS', 'FRUSTRATED'], '#BA55D3', 'high_negative'),
('SUSPICIOUS', 'Suspicious', -0.35, 0.55, ARRAY['distrustful', 'wary', 'skeptical', 'doubtful'], ARRAY['deception sensing', 'ally questioning', 'trap detecting'], ARRAY['PARANOID', 'CURIOUS', 'ANXIOUS'], '#8B008B', 'high_negative'),
('BORED', 'Bored', -0.25, 0.15, ARRAY['uninterested', 'restless', 'apathetic', 'listless'], ARRAY['before inciting incident', 'mundane life scenes', 'waiting periods'], ARRAY['RESTLESS', 'CURIOUS', 'IRRITATED'], '#A9A9A9', 'low_negative'),
('NEUTRAL', 'Neutral', 0.00, 0.30, ARRAY['calm', 'composed', 'balanced', 'steady'], ARRAY['scene transitions', 'observation moments', 'processing time'], ARRAY['CURIOUS', 'REFLECTIVE', 'PEACEFUL'], '#808080', 'low_positive');

-- Add more transition emotions for richer narratives
INSERT INTO morpheus_emotional_library (point_id, emotion_name, valence, arousal, synonyms, narrative_uses, transitions, display_color, quadrant) VALUES
('PROTECTIVE', 'Protective', 0.60, 0.70, ARRAY['defensive', 'guarding', 'shielding', 'watchful'], ARRAY['loved one in danger', 'mentoring scenes', 'guardian moments'], ARRAY['LOVING', 'DETERMINED', 'ANXIOUS'], '#228B22', 'high_positive'),
('VENGEFUL', 'Vengeful', -0.70, 0.85, ARRAY['vindictive', 'retaliatory', 'spiteful', 'grudging'], ARRAY['revenge plots', 'justice seeking', 'wrong righting'], ARRAY['ENRAGED', 'BITTER', 'DETERMINED'], '#8B0000', 'high_negative'),
('BITTER', 'Bitter', -0.65, 0.45, ARRAY['resentful', 'cynical', 'embittered', 'sour'], ARRAY['aftermath of betrayal', 'failed dreams', 'unfair treatment'], ARRAY['ANGRY', 'SAD', 'VENGEFUL'], '#800000', 'low_negative'),
('YEARNING', 'Yearning', 0.20, 0.45, ARRAY['longing', 'craving', 'pining', 'desiring'], ARRAY['separated lovers', 'lost home', 'unreached goals'], ARRAY['HOPEFUL', 'SAD', 'NOSTALGIC'], '#DB7093', 'low_positive'),
('RESIGNED', 'Resigned', -0.40, 0.20, ARRAY['accepting', 'surrendered', 'yielding', 'submitting'], ARRAY['giving up scenes', 'acceptance moments', 'letting go'], ARRAY['SAD', 'PEACEFUL', 'NUMB'], '#778899', 'low_negative'),
('DEFIANT', 'Defiant', 0.30, 0.80, ARRAY['rebellious', 'resistant', 'obstinate', 'unyielding'], ARRAY['standing against odds', 'refusing surrender', 'challenging authority'], ARRAY['DETERMINED', 'ANGRY', 'PROUD'], '#FF4500', 'high_positive');
