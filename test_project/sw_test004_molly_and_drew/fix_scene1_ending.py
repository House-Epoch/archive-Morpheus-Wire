# Fix Scene 1 ending — split compressed f_021/f_022 into proper atomic beats
# The proposal sequence needs 7+ frames, not 2

prov = lambda text, conf=1.0: {"source_prose_chunk": text, "generated_by": "morpheus", "confidence": conf}

# Remove the old compressed frames from frame_order
if "f_021" in graph.frame_order:
    graph.frame_order.remove("f_021")
if "f_022" in graph.frame_order:
    graph.frame_order.remove("f_022")

# Delete old frames and their dialogue/states
for fid in ["f_021", "f_022"]:
    if fid in graph.frames:
        del graph.frames[fid]

# Delete old dialogue d_020 through d_024 (they'll be recreated)
for did in ["d_020", "d_021", "d_022", "d_023", "d_024"]:
    if did in graph.dialogue:
        del graph.dialogue[did]

# Delete old cast states for f_021, f_022
for key in list(graph.cast_frame_states.keys()):
    if key.endswith("@f_021") or key.endswith("@f_022"):
        del graph.cast_frame_states[key]

# Fix f_020's next_frame_id
if "f_020" in graph.frames:
    graph.frames["f_020"].next_frame_id = "f_021"

# New frames for the proposal sequence
new_frames = [
    {
        "frame_id": "f_021", "scene_id": "scene_01", "sequence_index": 21,
        "formula_tag": "F01",
        "narrative_beat": "Warm shop light catches Drew's nervous fingers running along the fanny pack zipper. His weight shifts foot to foot. The wedding dresses behind him blur into soft white bokeh.",
        "source_text": "Drew fidgets. His fingers find his fanny pack zipper, run along it, let go. His weight shifts from foot to foot.",
        "source_beats": [
            "Drew fidgets. His fingers find his fanny pack zipper.",
            "His weight shifts from foot to foot."
        ],
        "location_id": "loc_005_white_room",
        "is_dialogue": True,
        "dialogue_ids": ["d_020", "d_021"],
        "suggested_duration": 6,
        "action_summary": "Drew nervously fidgets with fanny pack zipper, weight shifting, then announces he won something special — voice catching with anticipation",
        "emotional_arc": "rising",
        "visual_flow_element": "action",
        "continuity_chain": True,
        "previous_frame_id": "f_020",
        "next_frame_id": "f_022",
    },
    {
        "frame_id": "f_022", "scene_id": "scene_01", "sequence_index": 22,
        "formula_tag": "F11",
        "narrative_beat": "Extreme close-up on Drew's hands fumbling at the fanny pack. The zipper catches, tugs, opens. Fingers pull out a small plastic capsule. The shop's jewelry case light refracts through the cheap plastic.",
        "source_text": "His fingers fumble at the fanny pack zipper. It catches. He tugs. It opens. He pulls out a plastic capsule.",
        "source_beats": [
            "His fingers fumble at the fanny pack zipper. It catches.",
            "He tugs. It opens.",
            "He pulls out a plastic capsule."
        ],
        "location_id": "loc_005_white_room",
        "is_dialogue": False,
        "suggested_duration": 4,
        "action_summary": "Drew's trembling fingers fumble the fanny pack zipper, finally pulling out a small plastic capsule",
        "emotional_arc": "rising",
        "visual_flow_element": "action",
        "continuity_chain": True,
        "previous_frame_id": "f_021",
        "next_frame_id": "f_023",
    },
    {
        "frame_id": "f_023", "scene_id": "scene_01", "sequence_index": 23,
        "formula_tag": "F05",
        "narrative_beat": "Low angle looking up — Drew drops to one knee on the wedding shop floor. Ivory dresses frame him like cathedral pillars. The warm light falls across his upturned face. Molly's hand goes to her mouth, eyes widening with realization.",
        "source_text": "And then — without ceremony, without hesitation — he drops to one knee on the wedding shop floor. Molly's hand goes to her mouth. Her eyes go wide. She realizes what's happening.",
        "source_beats": [
            "He drops to one knee on the wedding shop floor.",
            "Molly's hand goes to her mouth.",
            "Her eyes go wide. She realizes what's happening."
        ],
        "location_id": "loc_005_white_room",
        "is_dialogue": False,
        "suggested_duration": 5,
        "action_summary": "Drew drops to one knee — Molly gasps, hand flying to her mouth as realization dawns",
        "emotional_arc": "peak",
        "visual_flow_element": "action",
        "continuity_chain": True,
        "previous_frame_id": "f_022",
        "next_frame_id": "f_024",
    },
    {
        "frame_id": "f_024", "scene_id": "scene_01", "sequence_index": 24,
        "formula_tag": "F06",
        "narrative_beat": "Close-up on Drew looking up from one knee. Shop light catches the moisture in his eyes. His voice shakes with absolute sincerity. The plastic capsule rests in his trembling palm.",
        "source_text": "Molly, I love you, and I wanna have babies with you and live happily ever after. Will you... Marry me forever?",
        "source_beats": [
            "Molly, I love you, and I wanna have babies with you.",
            "And live happily ever after.",
            "Will you... Marry me forever?"
        ],
        "location_id": "loc_005_white_room",
        "is_dialogue": True,
        "dialogue_ids": ["d_022"],
        "suggested_duration": 8,
        "action_summary": "Drew proposes from one knee, voice trembling — opens capsule and holds up the plastic ring like a priceless gem",
        "emotional_arc": "peak",
        "visual_flow_element": "dialogue",
        "continuity_chain": True,
        "previous_frame_id": "f_023",
        "next_frame_id": "f_025",
    },
    {
        "frame_id": "f_025", "scene_id": "scene_01", "sequence_index": 25,
        "formula_tag": "F04",
        "narrative_beat": "Close-up on Molly. Tears fill her eyes, catching the warm shop light. Her lips press together, fighting the emotion. Then they break open into the most radiant smile.",
        "source_text": "Molly's eyes fill. Her lips press together. Then they break open.",
        "source_beats": [
            "Molly's eyes fill.",
            "Her lips press together.",
            "Then they break open."
        ],
        "location_id": "loc_005_white_room",
        "is_dialogue": True,
        "dialogue_ids": ["d_023"],
        "suggested_duration": 5,
        "action_summary": "Molly's face crumbles from shock to tears to radiant joy as she cries 'Of course, you dummy!'",
        "emotional_arc": "peak",
        "visual_flow_element": "reaction",
        "continuity_chain": True,
        "previous_frame_id": "f_024",
        "next_frame_id": "f_026",
    },
    {
        "frame_id": "f_026", "scene_id": "scene_01", "sequence_index": 26,
        "formula_tag": "F11",
        "narrative_beat": "Macro close-up — Drew's careful fingers slide the cheap plastic ring onto Molly's finger. The plastic catches the shop light and scatters tiny prisms. Her hand trembles. The moment crystallizes.",
        "source_text": "Drew takes her hand — gentle, careful — and slides the ring onto her finger. The plastic catches the light.",
        "source_beats": [
            "Drew takes her hand — gentle, careful.",
            "Slides the ring onto her finger.",
            "The plastic catches the light."
        ],
        "location_id": "loc_005_white_room",
        "is_dialogue": False,
        "suggested_duration": 5,
        "action_summary": "Drew gently takes Molly's hand and slides the plastic ring onto her finger — the ring catches shop light",
        "emotional_arc": "peak",
        "visual_flow_element": "action",
        "continuity_chain": True,
        "previous_frame_id": "f_025",
        "next_frame_id": "f_027",
    },
    {
        "frame_id": "f_027", "scene_id": "scene_01", "sequence_index": 27,
        "formula_tag": "F02",
        "narrative_beat": "Medium two-shot — They embrace. She wraps her arms around his neck. He lifts her half an inch off the ground. They share a kiss. Molly raises her left foot behind her — like a fairy tale. Wedding dresses fill the soft-focus background.",
        "source_text": "They embrace. She wraps her arms around his neck. He lifts her half an inch off the ground. They share a kiss. Molly raises her left foot off the ground behind her — like a fairy tale.",
        "source_beats": [
            "They embrace. She wraps her arms around his neck.",
            "He lifts her half an inch off the ground.",
            "They share a kiss.",
            "Molly raises her left foot off the ground behind her."
        ],
        "location_id": "loc_005_white_room",
        "is_dialogue": False,
        "suggested_duration": 8,
        "action_summary": "Drew and Molly embrace, he lifts her slightly off the ground, they kiss — she raises her foot behind her like a fairy-tale princess",
        "emotional_arc": "peak",
        "visual_flow_element": "action",
        "continuity_chain": True,
        "previous_frame_id": "f_026",
        "next_frame_id": "f_028",
    },
    {
        "frame_id": "f_028", "scene_id": "scene_01", "sequence_index": 28,
        "formula_tag": "F07",
        "narrative_beat": "Wide shot — Staff and customers burst into applause. The Sales Lady has her hand over her heart. A customer wipes her eye. Molly laughs bright and hides her face in Drew's chest. His arms tighten around her. Two kids in love, in a wedding shop, in their own little world.",
        "source_text": "Staff and customers burst into applause. The Sales Lady has her hand over her heart. A customer wipes her eye. Molly laughs and hides her face in Drew's chest. His arms tighten around her.",
        "source_beats": [
            "Staff and customers burst into applause.",
            "The Sales Lady has her hand over her heart.",
            "Molly laughs and hides her face in Drew's chest.",
            "His arms tighten around her. His eyes close."
        ],
        "location_id": "loc_005_white_room",
        "is_dialogue": False,
        "suggested_duration": 10,
        "action_summary": "The shop erupts in applause — Molly laughs and buries her face in Drew's chest as he holds her tight, eyes closing, lost in their own world",
        "emotional_arc": "release",
        "visual_flow_element": "establishment",
        "continuity_chain": True,
        "previous_frame_id": "f_027",
        "next_frame_id": None,
    },
]

# Upsert all new frames
for f in new_frames:
    upsert_node(graph, "frame", f, prov(f["source_text"]))
    if f["frame_id"] not in graph.frame_order:
        graph.frame_order.append(f["frame_id"])

# Create dialogue nodes for the proposal sequence
dialogue_nodes = [
    {
        "dialogue_id": "d_020", "scene_id": "scene_01", "order": 20,
        "speaker": "Drew", "cast_id": "cast_001_drew",
        "start_frame": "f_021", "end_frame": "f_021", "primary_visual_frame": "f_021",
        "line": "[nervous, voice catching | ENV: indoor, close, normal] I...ah...won you something really special Molly.",
        "raw_line": "I...ah...won you something really special Molly.",
        "performance_direction": "nervous, voice catching with anticipation",
        "env_location": "indoor", "env_distance": "close", "env_intensity": "normal",
    },
    {
        "dialogue_id": "d_021", "scene_id": "scene_01", "order": 21,
        "speaker": "Molly", "cast_id": "cast_002_molly",
        "start_frame": "f_021", "end_frame": "f_021", "primary_visual_frame": "f_021",
        "reaction_frame_ids": ["f_022"],
        "line": "[leaning in, curious | ENV: indoor, close, quiet] What is it Drew?",
        "raw_line": "What is it Drew?",
        "performance_direction": "leaning in, curious and expectant",
        "env_location": "indoor", "env_distance": "close", "env_intensity": "quiet",
    },
    {
        "dialogue_id": "d_022", "scene_id": "scene_01", "order": 22,
        "speaker": "Drew", "cast_id": "cast_001_drew",
        "start_frame": "f_024", "end_frame": "f_024", "primary_visual_frame": "f_024",
        "reaction_frame_ids": ["f_025"],
        "line": "[voice shaking with sincerity, on one knee | ENV: indoor, intimate, quiet] Molly, I love you, and I wanna have babies with you and live happily ever after. Will you... Marry me forever?",
        "raw_line": "Molly, I love you, and I wanna have babies with you and live happily ever after. Will you... Marry me forever?",
        "performance_direction": "voice shaking with sincerity, absolute earnestness, on one knee",
        "env_location": "indoor", "env_distance": "intimate", "env_intensity": "quiet",
    },
    {
        "dialogue_id": "d_023", "scene_id": "scene_01", "order": 23,
        "speaker": "Molly", "cast_id": "cast_002_molly",
        "start_frame": "f_025", "end_frame": "f_025", "primary_visual_frame": "f_025",
        "line": "[tearing up, voice cracking with joy | ENV: indoor, intimate, quiet] Of course, you dummy!",
        "raw_line": "Of course, you dummy!",
        "performance_direction": "tearing up, voice cracking, joy breaking through tears",
        "env_location": "indoor", "env_distance": "intimate", "env_intensity": "quiet",
    },
]

for d in dialogue_nodes:
    upsert_node(graph, "dialogue", d, prov(d["raw_line"]))

# Cast frame states for new proposal frames
# f_021: Drew nervous, Molly expectant
states = [
    CastFrameState(cast_id="cast_001_drew", frame_id="f_021",
        frame_role="subject", action="fidgets_with_fanny_pack_announces_surprise",
        posture="standing", facing_direction="toward_molly", spatial_position="center_frame",
        eye_direction="at_other_character", emotion="nervous_anticipation", emotion_intensity=0.7,
        clothing_state="base", props_held=[], props_interacted=["prop_002_fanny_pack"],
        delta_fields=["action", "emotion", "emotion_intensity"]),
    CastFrameState(cast_id="cast_002_molly", frame_id="f_021",
        frame_role="subject", action="leans_in_curious",
        posture="standing", facing_direction="toward_drew", spatial_position="center_frame",
        eye_direction="at_other_character", emotion="curious_expectation", emotion_intensity=0.5,
        clothing_state="base", props_held=["prop_003_bouquet"],
        delta_fields=["action", "emotion"]),
    # f_022: Drew's hands close-up
    CastFrameState(cast_id="cast_001_drew", frame_id="f_022",
        frame_role="subject", action="fumbles_fanny_pack_zipper_pulls_out_capsule",
        posture="standing", facing_direction="toward_molly", spatial_position="center_frame",
        eye_direction="downward", emotion="nervous_determination", emotion_intensity=0.8,
        clothing_state="base", props_held=["prop_008_plastic_capsule"],
        props_interacted=["prop_002_fanny_pack", "prop_008_plastic_capsule"],
        delta_fields=["action", "eye_direction", "emotion", "props_held", "props_interacted"]),
    # f_023: Drew on knee, Molly reacting
    CastFrameState(cast_id="cast_001_drew", frame_id="f_023",
        frame_role="subject", action="drops_to_one_knee",
        posture="kneeling", facing_direction="toward_molly", spatial_position="center_frame",
        eye_direction="at_other_character", emotion="brave_vulnerability", emotion_intensity=0.9,
        clothing_state="base", props_held=["prop_008_plastic_capsule"],
        delta_fields=["action", "posture", "emotion", "emotion_intensity"]),
    CastFrameState(cast_id="cast_002_molly", frame_id="f_023",
        frame_role="subject", action="hand_to_mouth_gasps",
        posture="standing", facing_direction="toward_drew", spatial_position="center_frame",
        eye_direction="at_other_character", emotion="shocked_realization", emotion_intensity=0.8,
        clothing_state="base", props_held=["prop_003_bouquet"],
        delta_fields=["action", "emotion", "emotion_intensity"]),
    # f_024: Drew proposes
    CastFrameState(cast_id="cast_001_drew", frame_id="f_024",
        frame_role="subject", action="proposes_holding_up_ring",
        posture="kneeling", facing_direction="toward_molly", spatial_position="center_frame",
        eye_direction="at_other_character", emotion="trembling_sincerity", emotion_intensity=1.0,
        clothing_state="base", props_held=["prop_001_plastic_ring"],
        props_interacted=["prop_008_plastic_capsule", "prop_001_plastic_ring"],
        delta_fields=["action", "emotion", "emotion_intensity", "props_held"]),
    # f_025: Molly accepts
    CastFrameState(cast_id="cast_002_molly", frame_id="f_025",
        frame_role="subject", action="tears_up_accepts_proposal",
        posture="standing", facing_direction="toward_drew", spatial_position="center_frame",
        eye_direction="at_other_character", emotion="overwhelming_joy", emotion_intensity=1.0,
        clothing_state="base", props_held=["prop_003_bouquet"],
        delta_fields=["action", "emotion", "emotion_intensity"]),
    CastFrameState(cast_id="cast_001_drew", frame_id="f_025",
        frame_role="object", action="kneeling_holding_ring_up",
        posture="kneeling", facing_direction="toward_molly", spatial_position="foreground_below",
        eye_direction="at_other_character", emotion="hopeful_trembling", emotion_intensity=0.9,
        clothing_state="base", props_held=["prop_001_plastic_ring"],
        delta_fields=["frame_role", "spatial_position"]),
    # f_026: Ring slides on finger
    CastFrameState(cast_id="cast_001_drew", frame_id="f_026",
        frame_role="subject", action="slides_ring_onto_mollys_finger",
        posture="kneeling", facing_direction="toward_molly", spatial_position="center_frame",
        eye_direction="at_object", emotion="reverent_tenderness", emotion_intensity=0.9,
        clothing_state="base", props_held=[], props_interacted=["prop_001_plastic_ring"],
        delta_fields=["action", "eye_direction", "emotion", "props_held"]),
    CastFrameState(cast_id="cast_002_molly", frame_id="f_026",
        frame_role="subject", action="extends_hand_trembling",
        posture="standing", facing_direction="toward_drew", spatial_position="center_frame",
        eye_direction="at_object", emotion="breathless_joy", emotion_intensity=0.9,
        clothing_state="base", props_held=["prop_003_bouquet", "prop_001_plastic_ring"],
        delta_fields=["action", "eye_direction", "props_held"]),
    # f_027: Embrace and kiss
    CastFrameState(cast_id="cast_001_drew", frame_id="f_027",
        frame_role="subject", action="embraces_molly_lifts_her_slightly",
        posture="standing", facing_direction="toward_molly", spatial_position="center_frame",
        eye_direction="at_other_character", emotion="euphoric_love", emotion_intensity=1.0,
        clothing_state="base", props_held=[],
        delta_fields=["action", "posture", "emotion"]),
    CastFrameState(cast_id="cast_002_molly", frame_id="f_027",
        frame_role="subject", action="wraps_arms_around_neck_raises_foot",
        posture="standing", facing_direction="toward_drew", spatial_position="center_frame",
        eye_direction="at_other_character", emotion="fairy_tale_bliss", emotion_intensity=1.0,
        clothing_state="base", props_held=["prop_001_plastic_ring"],
        delta_fields=["action", "emotion"]),
    # f_028: Wide applause
    CastFrameState(cast_id="cast_001_drew", frame_id="f_028",
        frame_role="subject", action="holds_molly_tight_eyes_closed",
        posture="standing", facing_direction="toward_molly", spatial_position="center_frame",
        eye_direction="closed", emotion="pure_bliss", emotion_intensity=1.0,
        clothing_state="base",
        delta_fields=["action", "eye_direction"]),
    CastFrameState(cast_id="cast_002_molly", frame_id="f_028",
        frame_role="subject", action="laughs_hides_face_in_drews_chest",
        posture="standing", facing_direction="toward_drew", spatial_position="center_frame",
        eye_direction="closed", emotion="incandescent_joy", emotion_intensity=1.0,
        clothing_state="base", props_held=["prop_001_plastic_ring"],
        delta_fields=["action"]),
]

for s in states:
    key = f"{s.cast_id}@{s.frame_id}"
    s.provenance = Provenance(source_prose_chunk="Proposal sequence - Scene 1 ending", generated_by="morpheus", confidence=1.0)
    graph.cast_frame_states[key] = s

# Frame environments for new frames
envs = {
    "f_021": FrameEnvironment(
        lighting=FrameLighting(direction="ambient", quality="soft", color_temp="warm_golden",
            motivated_source="shop_ambient_and_jewelry_case_lights", shadow_behavior="gentle_fill"),
        atmosphere=FrameAtmosphere(temperature_feel="comfortable"),
        materials_present=["polished glass", "white fabric", "wood floor", "brass fixtures"],
        foreground_objects=["Drew's fanny pack", "his fidgeting hands"],
        midground_detail="Molly facing Drew, flowers in hand",
        background_depth="rows of white wedding dresses in soft focus"),
    "f_022": FrameEnvironment(
        lighting=FrameLighting(direction="top", quality="soft", color_temp="warm_golden",
            motivated_source="jewelry_case_light_refracting_through_capsule", shadow_behavior="sharp_hand_shadows"),
        atmosphere=FrameAtmosphere(temperature_feel="warm"),
        materials_present=["nylon fanny pack", "metal zipper", "cheap plastic capsule"],
        foreground_objects=["Drew's hands", "fanny pack", "plastic capsule"],
        midground_detail="blurred wedding shop interior",
        background_depth="warm golden bokeh"),
    "f_023": FrameEnvironment(
        lighting=FrameLighting(direction="side_left", quality="soft", color_temp="warm_golden",
            motivated_source="frosted_window_light", shadow_behavior="gentle_on_face"),
        atmosphere=FrameAtmosphere(temperature_feel="warm"),
        materials_present=["hardwood floor", "ivory fabric", "white satin"],
        foreground_objects=["Drew kneeling", "plastic capsule in palm"],
        midground_detail="Molly standing, hand to mouth",
        background_depth="wedding dresses like cathedral pillars"),
    "f_024": FrameEnvironment(
        lighting=FrameLighting(direction="top", quality="soft", color_temp="warm_golden",
            motivated_source="frosted_window_light_from_above", shadow_behavior="uplight_catching_moisture_in_eyes"),
        atmosphere=FrameAtmosphere(temperature_feel="warm"),
        materials_present=["hardwood floor", "plastic ring", "wedding shop ambience"],
        foreground_objects=["Drew's upturned face", "plastic ring held up"],
        midground_detail="Molly's silhouette above",
        background_depth="soft white wedding dress forest"),
    "f_025": FrameEnvironment(
        lighting=FrameLighting(direction="side_left", quality="soft", color_temp="warm_golden",
            motivated_source="frosted_shop_windows", shadow_behavior="gentle_fill_catching_tears"),
        atmosphere=FrameAtmosphere(temperature_feel="warm"),
        materials_present=["skin", "tears", "warm light"],
        foreground_objects=["Molly's face, tears catching light"],
        midground_detail="Drew kneeling below frame",
        background_depth="wedding shop soft focus"),
    "f_026": FrameEnvironment(
        lighting=FrameLighting(direction="top", quality="soft", color_temp="warm_golden",
            motivated_source="overhead_shop_light", shadow_behavior="dramatic_on_hands"),
        atmosphere=FrameAtmosphere(temperature_feel="warm"),
        materials_present=["plastic ring", "skin", "light refraction"],
        foreground_objects=["Drew's hand sliding ring onto Molly's finger"],
        midground_detail="their clasped hands",
        background_depth="blurred shop floor"),
    "f_027": FrameEnvironment(
        lighting=FrameLighting(direction="back", quality="soft", color_temp="warm_golden",
            motivated_source="frosted_window_backlight", shadow_behavior="rim_light_on_embrace"),
        atmosphere=FrameAtmosphere(temperature_feel="warm"),
        materials_present=["fabric", "skin", "white satin dresses"],
        foreground_objects=["Drew and Molly embracing"],
        midground_detail="wedding dresses framing the couple",
        background_depth="frosted shop windows glowing"),
    "f_028": FrameEnvironment(
        lighting=FrameLighting(direction="ambient", quality="diffused", color_temp="warm_golden",
            motivated_source="full_shop_lighting", shadow_behavior="minimal_soft"),
        atmosphere=FrameAtmosphere(temperature_feel="warm"),
        materials_present=["hardwood floor", "white dresses", "glass display cases"],
        foreground_objects=["Drew and Molly in center, embracing"],
        midground_detail="Sales Lady hand over heart, applauding customer",
        background_depth="full wedding shop wide view, dress forest"),
}

for fid, env in envs.items():
    if fid in graph.frames:
        graph.frames[fid].environment = env

# Frame compositions for new frames
comps = {
    "f_021": FrameComposition(shot="medium_close_up", angle="eye_level", lens="75mm T2.0",
        movement="static", focus="Drew's nervous energy"),
    "f_022": FrameComposition(shot="extreme_close_up", angle="slight_high", lens="100mm T2.0",
        movement="static", focus="hands and fanny pack"),
    "f_023": FrameComposition(shot="low_angle_medium", angle="low", lens="35mm T2.8",
        movement="slow_push_in", focus="Drew dropping to knee"),
    "f_024": FrameComposition(shot="close_up", angle="low", lens="85mm T1.8",
        movement="slow_push_in", focus="Drew's face from below"),
    "f_025": FrameComposition(shot="close_up", angle="eye_level", lens="85mm T1.8",
        movement="static", focus="Molly's tearful acceptance"),
    "f_026": FrameComposition(shot="extreme_close_up", angle="slight_high", lens="100mm T2.0",
        movement="push_into_detail", focus="ring sliding onto finger"),
    "f_027": FrameComposition(shot="medium_two_shot", angle="eye_level", lens="50mm T2.8",
        movement="static", focus="embrace and fairy-tale foot raise"),
    "f_028": FrameComposition(shot="wide_establishing", angle="eye_level", lens="24mm T5.6",
        movement="slow_pull_back", focus="couple in their world, shop celebrating"),
}

for fid, comp in comps.items():
    if fid in graph.frames:
        graph.frames[fid].composition = comp

# Prop state: ring moves from Drew to Molly at f_026
from graph.schema import PropFrameState
ring_on_molly = PropFrameState(
    prop_id="prop_001_plastic_ring", frame_id="f_026",
    condition="pristine", holder_cast_id="cast_002_molly",
    spatial_position="on_mollys_finger", visibility="visible",
    frame_role="active_focal",
    provenance=Provenance(source_prose_chunk="slides the ring onto her finger", generated_by="morpheus", confidence=1.0)
)
graph.prop_frame_states["prop_001_plastic_ring@f_026"] = ring_on_molly

print(f"Scene 1 ending fixed: 8 new frames (f_021-f_028), 4 dialogue nodes, {len(states)} cast states")
print(f"Total frames now: {len(graph.frames)}")
