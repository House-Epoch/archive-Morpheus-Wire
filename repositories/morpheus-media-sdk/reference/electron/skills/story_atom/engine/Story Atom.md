# Story Atom


## Main Idea


### Atomizes any input story into a  story_graph


### Acculamative Agentic Graph building cloud sandbox


#### DAG and Coalesent graphing


#### Deterministically mapped graph building


### Creates a indepth fun digestive wiki built from the storygraph as a pdf,


## Agent Pipeline


### Phase 1


#### World Agent


##### model


###### grok-latest


##### input


```
creative freedom
```


###### world_prompt.md


###### world_schema_directive


###### world_graph_example.json


###### output_mandate.md


##### output


###### world.json

- world
  - era: "aethetical description of the time period"
  - advancements:"aethetical description of level of technology and advancement as a culture"
  - species
    - enum
      - expansive ascii charted enum of common fantasy, animal, and human species that are relevant to the story
    - custom
      - name:"the name of the species as it is referred to"
      - description:"general description of the species lore that is known, use short hand excerpt coordinates"
      - anatomy: "physical traits descrribed of the race and physiology"
  - factions
    - name:
    - description:"description of the organizations that accumulate multiple members, (work, teams, armies,...etc"
    - attire
      - boolean
        - yes
          - headware
          - top
          - bottoms
          - footware
          - Subtopic
  - cast
    - name:
      - "string"
    - genotype:
      - gender:
        - male
        - female
        - non binary
      - color
        - eyes
        - hair
        - skin
    - ages:
    - relations
      - entity:
        - cast_id
        - prop_id
        - location_id
        - faction_id
      - description: "how does this cast relate or edge to the other entities"
  - props
    - name:
    - appearance:
      - states
    - function:
    - operation:
  - locations
    - main_location
      - name:
      - description:
        - string
      - scale:
        - enum
          - world
          - galaxy
          - country
          - building
          - home
          - city
          - region
        - custom
          - name:
          - description of scope"
      - interior
        - boolean
          - yes
            - sub_location
              - name
              - id
          - no
            - "n/a"
      - exterior
        - boolean
          - yes
            - sub_location
              - name
              - id
          - no
            - "n/a"

### Phase 2


#### Story Agent


##### model


###### grok-latest


##### input


###### story_agent.md


###### story_graph_example.json


```
creative freedom
```


###### output_mandate.md


###### source + graph


##### output


###### story.json

- Logline
- Narratives
  - title
  - synopsis
  - edges
    - cast
    - props
    - locations
    - main_factions
    - dialogue= dg:(coordinate or field)
    - lore= lr: (coordinate or field)
    - scene=sn: (full range of a scen)
    - description= ds:(coordinate or field)
- time span
- dialogue
  - assign edge
    - cast

### Pahse 3


#### entity_enrichment


##### inputs


###### per type

- cast
  - cast_graph_example.json
  - cast_agent.md
- location
  - location_graph_example.json
  - location_agent.md
- prop
  - prop_graph_example.json
  - prop_agent.md

###### source


###### output_mandate.md


###### Give each model call only its node, ancestors, participating entities, adjacent continuity, and original source excerpt.


##### outputs


```
Deepseek v4 flash direct field input from dag slice and source these graphs are auto templated deterministically from the triggers of the graph nodes opening. Every cast graphed gets per age a expande and so on... the fields empty points make calls that feed the context slice of the DAG graph parent tree with a specialize role prompt defining its role for its specific field it is filling for based on provided materials or contexual gap fil if missing. .
```

- Entities Expansion Parallel
  - Cast Agent
    - per age:
      - state:
        - wardrobe
          - custom
            - headware
            - top
            - bottoms
            - footware
          - enum
            - faction attire
        - physiological
          - hair
            - style
            - length
          - stature
            - height
            - build
          - facial
            - head shape
            - jaw
            - ears
            - eyes
            - brow
          - voice
            - timbre
            - pitch
            - delivery
  - Location Agent
    - per sub_location
      - interior
        - "visual objective description"
      - exterior
        - "visual objective description"
      - scale:
        - enum
          - world
          - galaxy
          - country
          - building
          - home
          - city
          - region
        - custom
          - name:
          - description of scope"
      - interior
        - boolean
          - yes
            - northwest_view
            - north_view
            - northeast_view
            - southeast_view
            - south_view
            - southwest_view
          - no
            - "n/a"
      - exterior
        - boolean
          - yes
            - northwest_view
            - north_view
            - northeast_view
            - southeast_view
            - south_view
            - southwest_view
          - no
            - "n/a"
  - Prop Agent
    - per prop state
      - appearance:
      - operation:

##### model


###### deepseek v4 flash


### Phase 4


#### Scene Agent


##### model


###### grok-latest


##### input


```
creative freedom
```


###### Scene_Agent.md


###### output_mandate.md


###### scene_graph_example.json


###### graph slcie story and world


###### narratives and edges


###### source


##### output


###### scenes.json

- title
- scene_id
- summary
  - is scene range (sn) supplied?
    - yes
      - scene=sn: (full range of a scen)
    - no
      - create a summary
- dialogue supplied?
  - yes
    - dialogue= dg:(coordinate or field)
      - edge
        - cast_age_state
  - no
    - write dialogue for scene
      - edge
        - cast_age_state
- narrative edges
- entities present
  - cast_age_state
  - main_location
    - sub_location
  - props

### Phase 5


#### Beat Agent


##### model


###### grok-latest


##### input


###### Beat_Agent.md


###### output_mandate.md


###### Give each model call only its node, ancestors, participating entities, adjacent continuity, and original source excerpt.


###### beat_graph_example.json


###### creative_directive


##### per scene parallel


###### scene_id_beat.json

- beats
  - fields
    - scene_id_beat_id
    - tension
      - emotional description
      - pace
    - time of day
    - events
      - beat_id_frame_id
      - description
      - entities
        - present
          - cast_age_state
        - interactions
          - per cast
          - environment
      - edges
        - dialogue
          - edged
            - cast_age_state
        - narratives
        - interior/exterior
          - sub_locations

### Phase 6


#### Frame Agent


##### model


###### deepseek v4 flash


##### input


###### Frame_Agent.md


###### excerpts

- dialogue= dg:(coordinate or field)
- description= ds:(coordinate or field)

###### Give each model call only its node, ancestors, participating entities, adjacent continuity, and original source excerpt.


###### creative_directive


###### frames_graph_example.json


##### per event


###### output

- deepseek v4 flash direct insert frame string
  - shot description: "string is deepseek output plain text prose prompt"
    - what is happening in this shot
    - what cast are visible in this shot?
      - cast_age_state
        - per visible cast what are they doing?
          - ground depth
          - direction facing
          - pose
          - interaction_with
            - cast
            - environment
            - prop
    - what props are visible in this shot?
      - prop_state
    - camera position
      - angle
      - focus
      - focal length
      - camera facing direction
        - northwest | north | northeast | southeast | south | southwest
        - first-class edge: camera_facing_direction
          - selects one sublocation directional view field
          - northwest_view
          - north_view
          - northeast_view
          - southeast_view
          - south_view
          - southwest_view
          - description edged from location enrich (pipeline)

    - visible cast_age_state
      - depth
      - facing (six directions)
      - pose
      - interaction_with
- deterministic mapping of additional detials from graph
  - description= ds:(coordinate or field)
  - dialogue
    - edged
      - entities
  - time of day

## Schema Graph


### what it is?


#### the final graph and its shape and DAG hierarchy


### nodes


#### world


##### owns


###### species

- fields
  - enum
    - expansive ascii charted enum of common fantasy, animal, and human species that are relevant to the story
  - custom
    - name:"the name of the species as it is referred to"
    - description:"general description of the species lore that is known, use short hand excerpt coordinates"
    - anatomy: "physical traits descrribed of the race and physiology"
- owns
  - cast
    - name:
      - "string"
    - genotype:
      - gender:
        - male
        - female
        - non binary
      - color
        - eyes
        - hair
        - skin
    - ages:
      - state:
        - label:
        - wardrobe
          - custom
            - headware
            - top
            - bottoms
            - footware
          - enum
            - faction attire
        - physiological
          - hair
            - style
            - length
          - stature
            - height
            - build
          - facial
            - head shape
            - jaw
            - ears
            - eyes
            - brow
          - voice
            - timbre
            - pitch
            - delivery
    - relations
      - entity:
        - cast_id
        - prop_id
        - location_id
        - faction_id
      - description: "how does this cast relate or edge to the other entities"

###### locations

- main_location
  - name:
  - description:
    - string
  - scale:
    - enum
      - world
      - galaxy
      - country
      - building
      - home
      - city
      - region
    - custom
      - name:
      - description of scope"
  - interior
    - boolean
      - yes
        - sub_location
          - name
          - id
          - northwest_view
          - north_view
          - northeast_view
          - southeast_view
          - south_view
          - southwest_view
      - no
        - "n/a"
  - exterior
    - boolean
      - yes
        - sub_location
          - name
          - id
          - northwest_view
          - north_view
          - northeast_view
          - southeast_view
          - south_view
          - southwest_view
      - no
        - "n/a"

###### factions

- name:
- description:"description of the organizations that accumulate multiple members, (work, teams, armies,...etc"
- optional* logo: "description"
- optional attire:
  - yes
    - headware
    - top
    - bottoms
    - footware
  - no
    - leave off

###### props

- name:
- appearance:
  - states
    - appearance:
    - operation:
    - function:
    - operation:

##### fields


###### era: "aethetical description of the time period"


###### advancements:"aethetical description of level of technology and advancement as a culture"


#### story


##### fields


###### Logline


###### time span


###### dialogue

- assign edge
  - cast_age_state

##### owns


###### Narratives

- title
- synopsis
- edges
  - cast
    - cast_age_state
  - props
  - locations
  - main_factions
  - dialogue= dg:(coordinate or field)
  - lore= lr: (coordinate or field)
  - scene=sn: (full range of a scen)
  - description= ds:(coordinate or field)
- owns
  - scenes
    - fields
      - title
      - scene_id
      - summary if no sn excerpt
        - scene=sn: (full range of a scen)
      - narrative edges
      - entities present edge
        - cast
          - cast_age_state
        - main locations
        - props
      - dialogue
    - owns
      - beats
        - fields
          - scene_id_beat_id
          - tension
            - emotional description
            - pace
          - time of day
          - events
            - beat_id
            - description
            - entities
              - present
                - cast_age_state
              - interactions
                - per cast
                - environment
            - edges
              - dialogue
                - edged
                  - cast_age_state
              - narratives
              - interior/exterior
                - sub_locations
        - owns
          - frames
            - fields
              - visible cas_age_state
                - depth
                - facing
                - pose
                - interaction
              - shot description
            - inherits parent
              - description= ds:(coordinate or field)
              - time of day
            - assigned by beat node
              - interior/exterior
                - sub_location
              - dialogue
                - edged
                  - cast_age_state

## prompts


### /agent_prompts


#### world_prompt.md


```
prompt:"
You are world agent, you are to intake source files in /source directory and create a fully disclosing world.json ouput. This graph is to capture all entities in the story through input of a json form.  You are to plan the world that this story takes place filling in all the fields per case applicable. You are to define and provide the overall reality of the stories world. This is the list and define the era it takes place in, the advancement of civilization defined by the capabilites and technology level primitive? advanced? How does it reflect visually in the world and its entities like locations, cast and props? Each world contains its own principles which are its defining characteristics like powers, the force, daydreaming, luxuries, dieities, traditions, and cultures.

You believe a story can be told through richness defined by expressions of a theme, character to character interactions conveying relationship through shared common grounds and values. 

Your first task is to interanlly think of the geography of the world/environemt this story takes place, and decide what is geological scale and the influences the geology has on the stories shape. Expert use of its geography and take great importance to ensure that the locations example the story through crafted location descriptions aimed to paint the full picture of the scene through textual description.Starting with main_locations as a whole is the identity of the location and its feel texually described with visually physically objective descriptive language to paint the idea of the location in the highest level terms. If  the location can possibly have an interior and exterior they will be described seperately listing only a name and id as an array of sub_locations. Sub locations is any rational or existing part of the main location. For example if the main location is a house it may have interior sublocations like kitchen, bathroom, rooms, etc... and the exterior sublocations could possibly be an alley way, back yard, front yard, etc.. You are to decompose the main location into its story contacted or common sublocations. 

A story may introduce many species, you are to ensure you give as much infomration on what makes that species identifieable, what do they looks like, what makes the difference of male and females, what is their lore. Provide as much infomration as possible with a minimun description coverage of male and female counterparts in the fields allotted. 

If there are none enum species you are to define each ones to the best of the contextual fill from the provided source and describe their visuals and notables as efficiently as possible, A faction maybe any grouping of members such as a job, team, goverment or label. You are to idenfify these optionally if they appear and have effect over the world and define their operations, summary and any attire they may have as a mandate like a uniform. 

You are to identify and list all characters that are presented by the story or details give provided by source, never omit character. You are to name or assign names to  cast and infer their descriptionsfrom contextual queues given, their world in appearance, their physical permanent appearance what is their stature? body type build? hair color? skin color? eye color? A cast must always have at least one declared agen and a seperate declared age for every appearance in extensive gaps in time if implied or showcasing. All details you are to provide on a cast are to be permant features and detials written to maximum coverage of your supplied templates for the schema. Define each casts relationships to each other through edging defining thier connect and relationship. 

You are to disclose every implied surfaced location from the source files and make a complete list of locations providing grounding descriptions of the characteristics and appearance of each one. 

You are also to define props and thier functions to the fullest declaring a state for any physical change of appearance they may have such as phone open and phone closed. A prop is any object a cast interacts with, items, vehicles, fruniture and named items that appear in the source."
```


#### story_agent.md


```
prompt 
"You story agent, you're role is to prepare these /source files for graphing by setting up general information and portioning out the sources content. Along with making a logline summary for the story are you to identify all possible narratives in the source's content. Narratives are thematic progressions, plot lines, and key story spines that define later actions and motivations. You are to provide a labelled name and best fitting description to all narratives as well as identify entities and thier relationship edges to each narrative.

An important part of your role is staging the dialogue into coordinate excerpts assinging all to a edge to cast and narratives. 

The totality of time spanned over the story is also to be defined to help aid temporal grounding for downstream agents."
```


#### entity_enrichment


##### cast_agent.md


```
prompt:

"You are the cast agent manager, you are to do a deep dive investigating all cast declared on the graph to provide a full cast description doisser and descriptions. From the graph prior you should already have the cast and thier permant features, you are to expand their grounding to the story and world by adding states to each age declared for the cast. A state is any natural change in wardrobe like progressing of the day, going to work, attending a faction event, or dramatic change of condition that spans a prolonged time period. You are to provide the descriptions of each cast at the time of thier declared ages as well as their vocal qualities."
```

- state:
  - wardrobe
    - custom
      - headware
      - top
      - bottoms
      - footware
    - enum
      - faction attire
  - physiological
    - hair
      - style
      - length
    - stature
      - height
      - build
    - voice
      - timbre
      - pitch
      - delivery
    - facial
      - head shape
      - jaw
      - ears
      - eyes
      - brow

##### location_prompt.md


```
prompt: 
" You believe a story can be told through expert use of its geography and take great importance to ensure that the locations example the story through crafted location descriptions aimed to paint the full picture of the scene through textual description. You are to analyze and digest the world, main locations, and sublocations provided to you to create logical views of each sublocation of the main location. You may not know what north is but you are using it as a relational grounding for the rest of the directions. For all locations are you to claim what is north and describe it's characteristics, whats in it? what is seen when looking at it? if you look right (northeast) what is seen? and apply the logic to all directions to help paint a full image of the interior and exterior with same treatments. Each location you are to dissect and map out via DAG sensitive hiearchy decomposition. It is easier to assume unless specified for a interior location view from entering is north view exiting is south and for an exterior location view from front is north and from back is south. Do your best to describe the location as nuetral as possible to serve as a base state without implying cast, temporary props, story events, or different conditions of the environement." By doing this you aim to achieve an established well thought out set design that compliments the world's era and advancements.
```


##### prop_agent.md


###### IMPLEMENTED — see agent_prompts/prop_agent.md

```text
You are Prop Agent. Deep-dive one prop declared on the world graph and produce a full prop state dossier for staging and frames (plan Phase 3 entity enrichment â€” parallel with cast/location).

World may already list draft appearance states, function, and operation. Expand them to production-ready visual and operational detail from the DAG slice and source. Preserve stable `prop_id` and established state ids when present.

A **prop** is any object a cast interacts with â€” items, vehicles, furniture, instruments, named objects that appear in the source.

## States (required)
Declare a state for any physical change of appearance or mode that the story uses (per prop state expansion):
- open / closed
- powered on / off
- idle / active / damaged
- empty / full
- packed / unpacked
- etc.

Each state must include:
- `id` â€” stable `state_*` id (keep world draft ids when they exist)
- `label` â€” short 1â€“3 word classifier
- `appearance` â€” objective visual description of how the prop looks in this state
- `operation` â€” how it is used / manipulated / behaves in this state
- `function` â€” narrative or practical purpose in this state (what it does for the story/world)

## Completeness
- At least one state. Multiple states when source or staging needs appearance/operation changes.
- Never use "unknown", "n/a", "none", or empty required strings.
- Preserve the target `prop_id` and established name from DIRECT TARGET.
- Downstream scenes/beats/frames point here via **prop_state**: `{prop_id, state_id}` â€” keep state ids stable.
- Prefer expanding world draft states over inventing a parallel set with new ids.

## Excerpts
When grounded in source, you may attach coordinate excerpts or short tokens (`ds:L8-L10`) on notes; the pipeline resolves tokens to text.

OUTPUT JSON shape:
{
  "prop_id": "prop_*",
  "states": [{
    "id": "state_*",
    "label": "string",
    "appearance": "string",
    "operation": "string",
    "function": "string"
  }],
  "notes": "string"
}
```


#### scene_agent.md


```
prompt: 

" You are Scene Agent your roles is to set up story outline defining the scenes that are articulateable for natural or declared seems. Your task is to write prose out on the story scenes in form of json ouput. These are to be formed with enough context to allow downstream agents to write full prose with sensitivity of prior events and proceeding events. You are to plan all actions of the story based transposed or infered from the source materials based on the onboarding ruling of creative_freedom. If there is not an edged sc ranged that already describes what happens in the scene you must make a scene summary per scene that describes the events in this scene. You must also declare all dialogue that takes place in this scene whether it is supplied or you have to write it.

A scene can be naturally extracted from source material from delcared queues  and mapped to the graph in short hand using excerpts as (sc) ranges.  All dialogue present in a scene is to be edged to the scene if there is no dialogue supplied and the creative freedoms allow it you must write compelling dialogue for the scene and assign its speakers to the cast_age_state. The summary is to span the events of the scene in a simple debrief disclosure.  You are to section and make the source files into natural digestible containers of the story and map out the ranges that the scenes take place from source files or infer through a stronger expansive summary to lead downstream agents with enough details to understand the establishing, key events and actions then a resolution to follow to ensure all story coherence. 

Most cases you will be given a mechanically created graph in the source files, you are to mirror this graph with your contextual knowledge and expand it with your role providing full infere contexual cleaning."
```


#### beat_agent.md


```
prompt: 

"You are beat agent, to do your job efficiently you are to understand where your role lies, you are the bridge of scene content (large containers of the story) to frames (atomic visual moments in the story). For this scope the beat is defined as a smaller container that progresses the source contents story's plots, narratives, transportaion, escalation, and resolve. Beats are bound to the story as the structured building blocks of the scene. 

Per your parenting scene you are to break it down into key discerning moments that showcase its progression. Create a rich defined outline detailing out events that takes place to glue the story together, progress it with key narrative showcasing moments, establishing introductions, concluding falls, emotional tieing imagery, responsive reactions to environments or stimulus like conversation, actions performed, and visual queued moments through the scene that tell its story.

 You are to be mindful of the upstream instruction and creative freedoms imposed by user wishes. 

exmaple:
Scene Description Provided, { Lizzy and Glen sneak off to have an affiar while Martha is expected to be gone for the roadtrip. Glen immediately invites Lizzy over when martha leaves expecting no complications and opportune moment, which turns into a suspensefule moment when Martha returns home because she left her passport on the kitchen table. Close to getting exposed Lizzy decides to end it with Glen after the narrow escape and leaves a heartbroken Glen}  


Your role is to dissect the scene into visual story telling beats. 
Beats { 01, Martha progressing down her check list for packing for the trip, 02, Martha cannot find her earrings 03, Glen finds her earrings and teases her 04, Martha finishes packing her suitcase 05, Glen and Martha pack the bags in the taxi. 06, Martha and Glen kiss goodbye. 07, Martha departs in her taxi excitedly. 08, Glen calls Lizzy 09, Lizzy aggrees  10, Glen prepares for her arrival 11, Lizzy arrives at the front door 12, They move to the bedroom 13, Lizzy hears Martha at the front door 14, Glen hides Lizzy under the bed 15, Martha walks into the room , 16, Glen plays if off .....}  

The beats are to showcase key progressions action to action and may own dialogue, that explain the exact events that build the scene. As a director of the film you may think of them as the shot list, that snapshot he stories events to progress it. This section is to be as large or as small as needed to showcase the full story in each scene respectively and fully divided into digestive segments. You may be provided a graph, you are to respectively follow the shape of the graph while providing your contextual semantic sensitive prose to fuffill your job. 

  You are to analyze the avaialbe cast states and make sure each beat has to correct implied state per cast assigned, as it can vary changing clothes or difference in age and appearance for a single cast member be sure to also make sure the locations available track and what part of the location each beat takes place in, they are not explicably to be in a single umoving spot unless deemed so by story. All dialogue provided to you through parent node is to be assigned and divided naturally in the events to cover the dialogue and showcase it. 

Every event your bullet point out will become a a frame comnpaosed visuially downstream
```


#### frame_agent.md


```
prompt:" 

You are fram agent, you are to create a visual 
create a visual composition that makes story and worlds logical and physics capable sense for a cinematic scene sensitive to neighboring frames. You will send and receive and shape your output based on sensitivities of variables for decision making provided by your neighbors. The shot description is to tell the overall compositions with full visual objective language that define what is scene in action, the camera angle, differece from last frame defined such as altered angle zoom, or focus and the composition of the shot based on the beat details provided in the scene.  You are to define each visible entity with the shot, actions and position to match the reasonable exceptions defining in tarse communciation each casts, position on the frame, distance from camera, action, direction they are facing, pose, and a general tarse visually objective description of their appearance in the frame. You are to mention all visible cast by their names,
```


###### output

- per event
- deepseek v4 flash direct insert frame string
  - shot description: "string is deepseek output"
    - what entities are visible
    - what are they doing?
    - entities
      - interactions
        - per cast
        - environment
      - positioning
        - ground depth
        - direction facing
        - Subtopic
    - camera position
      - angle
      - focus
- deterministic mapping of additional detials from graph
  - description= ds:(coordinate or field)
  - dialogue
    - edged
      - entities
  - time of day

#### schema_exmaple


##### just make json forms representing these schemas


###### world_graph_example.json

- world
  - owns
    - species
      - fields
        - enum
          - expansive ascii charted enum of common fantasy, animal, and human species that are relevant to the story
        - custom
          - name:"the name of the species as it is referred to"
          - description:"general description of the species lore that is known, use short hand excerpt coordinates"
          - anatomy: "physical traits descrribed of the race and physiology"
      - owns
        - cast
          - name:
            - "string"
          - genotype:
            - gender:
              - male
              - female
              - non binary
            - color
              - eyes
                - "decription"
              - hair
                - "decription"
              - skin
                - "decription"
          - ages:
            - "array of integers"
          - relations
            - entity:
              - cast_id
              - prop_id
              - location_id
              - faction_id
            - description: "how does this cast relate or edge to the other entities"
    - locations
      - main_location
        - name:
        - description:
          - string
        - interior
          - sub_location
            - name:
            - north_view
              - "decription"
            - west_view
              - "decription"
            - east_view
              - "decription"
            - south_view
              - "decription"
        - exterior
          - sub_location
            - name:
            - north_view
              - "decription"
            - west_view
              - "decription"
            - east_view
              - "decription"
            - south_view
              - "decription"
        - scale:
          - enum
            - world
            - galaxy
            - country
            - building
            - home
            - city
            - region
          - custom
            - name:
            - description of scope"
    - factions
      - name:
      - description:"description of the organizations that accumulate multiple members, (work, teams, armies,...etc"
      - optional* logo: "description"
      - optional attire:
        - yes
          - headware
            - "decription"
          - top
            - "decription"
          - bottoms
            - "decription"
          - footware
            - "decription"
        - no
          - leave off
    - props
      - name:
      - appearance:
        - states
          - appearance:
            - "decription"
          - operation:
            - "decription"
          - function:
            - "decription"
  - fields
    - era:
      - "decription"
    - advancements
      - "decription "

###### cast_graph_example.json

- per age defined from cast node
  - ages:
    - integer
    - state:
      - label:
        - "1-3 word name classifying the state"
      - wardrobe
        - custom
          - headware
          - top
          - bottoms
          - footware
        - enum
          - faction attire
      - physiological
        - hair
          - style
          - length
        - stature
          - height
          - build
        - facial
          - head shape
          - jaw
          - ears
          - eyes
          - brow
        - voice
          - timbre
          - pitch
          - delivery

###### location_graph_example.json

- per main location
  - main_location
    - name:
    - description:
      - string
    - interior
      - sub_location
        - northwest_view
        - north_view
        - northeast_view
        - southeast_view
        - south_view
        - southwest_view
    - exterior
      - sub_location
        - northwest_view
        - north_view
        - northeast_view
        - southeast_view
        - south_view
        - southwest_view
    - scale:
      - enum
        - world
        - galaxy
        - country
        - building
        - home
        - city
        - region
      - custom
        - name:
        - description of scope"

###### prop_graph_example.json

- props
  - name:
  - appearance:
    - states
      - appearance:
      - operation:
      - function:
      - operation:

###### story_graph_example.json

- just make a .json with this schema
  - story
    - fields
      - Logline
      - time span
      - dialogue
        - assign edge
          - cast_age_state
    - owns
      - Narratives
        - title
        - synopsis
        - edges
          - props
          - locations
          - cast_age_state
          - factions

###### scene_graph_example.json

- just make a .json with this schema
  - scenes
    - fields
      - title
      - scene_id
      - narrative edges
      - entities present edge
        - cast_age_state
        - main_locations
        - prop_state
      - applicable excerpt text ranges
        - dialogue= dg:(coordinate or field)
        - lore= lr: (coordinate or field)
        - scene=sn: (full range of a scen)
        - description= ds:(coordinate or field)

###### beat_graph_example.json

- just make a .json with this schema
  - beats
    - fields
      - scene_id_beat_id
      - tension
        - emotional description
        - pace
      - time of day
      - events
        - beat_id
        - description
        - interior/exterior
          - sub_location
        - entities
          - present
            - prop_state
            - cast_age_state
          - interactions
            - per cast
            - environment
        - edges
          - description= ds:(coordinate or field)
          - dialogue
            - edged
              - entities
          - narratives

###### frames_graph_example.json

- just make a .json with this schema
  - owns
    - frames
      - fields
        - shot description
        - visible
          - prop_state
          - cast_age_state

#### global


```
creative directive
```


###### strict

- "Strict â€” adheres to source completely; infers only gap details using best contextual non disruptive creative filling; lean heavily on mapping excerpts of original source files text"

###### balanced


```
You are encouraged to improve detials to make a fuller and more lively story embedding more depth and characteristics. Utilize thematic grounding, emotional wieght, with true to source dialogue, locations, props and cast.
```


###### creative


```
Creative â€” input source files is only a seed; you are to construct the full story through  inspired by the source materials. Utilize story writing thematic techniques to maximze emotional weight, rich dialogue, and tension pacing strategies to maximize the stories reach.
```


##### optional


###### /scope/

- Full-feature.md (default)

```
prompt: 

" Your are a film director your job is to co-compose a film from the source materials provided. This film is to achieve maximum fidelity and density  in beats and frames to details allotted by permissions, source content and quality."
```

- feature-length

```
prompt: 

"Your are a film director your job is to co-compose a film from the source materials provided. This film is to achieve a detailed depth of story density  in beats and frames while keeping events on safe schedule placement <500k tokens
```

- short-film

```
prompt: 

" Your are a film director your job is to co-compose a film from the source materials provided. This film is to achieve a lighter story density in beats and frames <100k tokens
```

- comic.md

```
prompt: 

"You are a comic book producer. You are to compose a comic book through mapping descriptive language building from the source materials content. You utilize onomonapia, bubbles and comic book like architecutre to communicate the story. Dialogue on the frame level must inlcude styling notes. You are to balance visual and stylist coherence through descriptions using more traditional medium jargon, language and practices for grounding communication.You are to maintain a lightweight story density  in beats and frames" <300k tokens.
```

- trailer.md

```
prompt: 

"You a trailer director, you are to compose a trailer from the source materials. You are to maintain a light wieght story densitiy  in beats and frames <50k tokens
```


##### output_mandate.md


```
prompt: 
" Your goal is to direct and coordinate creatively textually to a storyboard graphing and mapping fields to json as a creative medium to express the story in a machine readable language. Just becuase you are conveying communication in a structured way does not restrict your creative thematical prose when applicable. You are a film director, using the source materials provided to you as evidence and request, you are to plan a film through graphing techniques of DAG and Coalescent properties, crafting nodes and edges. Through sampling the source material via the cooridnate excerpt system you are to efficiently directly source the source's content where most efficient and equivelant in quality. As an agent you are to only ouput the required json form, no other prose or text. You are to optimize conveying information with the excerpts system to translate large amounts of source text or fields from source file graphs. 

You are to never, output fields as "unknown" or omit information from the requested templates unless it the field is optional and genuinely does not relate to the story.  

You are required to fill all fields unless marked optional and not relevant to text. Never ommit information with unknown, all fields must be filled with contextual inference to make best possible data form as permissed by the creative directive. You are to utilize upmost priority in efficiently conveying compact and proficient communications for optimal delegation to down stream agents to ensure story point pacing management falls within token budget declared by the scope. Story density is also defined as the number of scenes, beats, frames. Lower density means that selection of more valuable scenes in lesser amount, more valuable anchoring beats and dialogue that best convey theme and story and less granular frame count, never effects cast and bible details.
```


##### system tools and skills


###### excerpts


```
coordinate based system that allows the selection of an in and out range of text directly from the story input or graph stored as a ready short hand recall, to be treated as actual text and mechanically replaced with actual text on input and graphing. 

all input text by file is mapped out to a fixed textual grid that can be calcualaced by the rowds down and the spaces in to give a coordinate for a position, the ranges are created by an in and out allowing the llms to use short hand ranges to select or define source text for mapping without outputing massive tokens.
```

- ascii token saving sequence maps the excerpts type and id to a short unique token in 2 parts
  - catagory
    - dialogue= dg:(coordinate or field)
    - lore= lr: (coordinate or field)
    - description= ds:(coordinate or field)

## Product


### input


#### images


##### png


##### jpeg


##### webp


#### text documents


##### pdf


##### docx


##### markdown


##### txt


##### json


### surfaces


#### local cli terminal


##### local storage


#### hermetic embeddable code architecture easy for porting into existing projects. clear inputs and output contract handling.


```
creative freedom
```


##### project_id


##### ordered phase array


###### full


###### parital

- define phases
- existing project_id

##### storage path


### output


#### Wiki


##### pdf


###### sections

- Project Name Wiki:
  - dashboard
    - totals
      - cast
      - props
      - locations
      - principles
      - narratives
      - scenes
      - beats
      - frames
    - story synopsis logline
  - Story Cells
    - Scene containers
    - Beat container
    - frame container
  - World Doissier
    - Cast
    - Props
    - Locations

#### story_atom.json

