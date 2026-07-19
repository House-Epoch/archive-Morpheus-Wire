# Morpheuswire.io


## Main Idea


### media creation pipeline 


### intakes text documents, prompt and image media, webp,png, jpg  to craft a project storyboard and output media


## surfaces


### web


#### user


##### name


##### email


##### storage


##### wallet


##### sub tier


##### permissions


###### share data


###### newsletter


###### beta enlist


##### security


##### log out


#### project view


##### recent projects


##### last project view


##### all projects pagination


##### news channel


#### admin console


##### Dashboard


##### System Metrics


###### view data graphs


- subscription pie chart

- project scope pie chart

- traffic graph

###### totals


- projects

- users

- jobs

##### Finiancials


###### export csv statements


###### via profit margins charts


##### Users


###### members


- invite user

- manage users

- credit user

- user metrics

###### staff


- assign permissions

##### Posts


###### promotion link manager


###### news post


#### studio


##### components


###### timeline


- tools

- views

- dialogue

- frames

###### Project Viewport


- Tabs

  - Outline

  - Cast

  - Props

  - Locations

  - Script

  - Storyboard

  - Video

  - output

###### Morpheus Agent Chat


- Subtopic

###### Gaia Bible


- Tabs

### local terminal cli envolope


#### byo api env


#### no login


#### local storage pathing


#### auto generated "project_name"_wiki.pdf


## pipeline/


### onboard


#### project_name


#### scope


##### Defines the final output media. Multiple scopes can be active (e.g., both Comic and Film). The chosen scopes activate the corresponding downstream agents.


##### Film


##### Comic


##### Trailer


#### idea


##### Upload Documents


##### Input "Pitch" Prompt


##### Upload Reference Images user can label them by adding name or just upload and let the model decide how to use the provided images


#### media_style (prefix prompt maps)


##### Anime


##### Live Action


##### Claymation


##### 3d Render


##### 2d Animation


##### Western Comic


### stage 1 


#### call story atom stages 1-4


##### render outline tab and empty entity cards to tabs, 


##### morpheus agent editing and conversation


##### wait for user approval before continuing, 


### stage 2 


#### reference image generation


##### cast


###### base first (replicate-zimage) 


###### states after with base input image (nano banana)


##### props


###### base first (replicate-zimage) 


###### states after with base input image (nano banana)


##### locations


###### optional spatial lang 3d renders to 3x3 grid


- spatial lang outpus previs view of location and stiches 3x3 previs image 

  - generate 3x3 grid view of location (nano banana)

  - seperate the grid into seperate images and tag

##### morpheus agent editing and conversation


##### waits for user approval


### stage 3


#### story atom phase 5-6


##### script tab renders in scene containers the beats and their frames neatly with dialogue excerpts blocked by speaker in the script tab


##### morpheus agent editing and conversation


##### waits for user approval


### stage 4


#### frame geneation


##### optional Spatial Lang "act" previsual image


##### reference images input in order


###### 1.


- previsual if ready

###### 2.


- location reference

###### 3.


- cast_state reference

###### 4.


- prop references

###### 5.


- prompt_sheet.png (for overflow prompt text)

##### morpheus agent editing and conversation


##### waits for user approval


### stage 5


#### video generation


##### grok r2v


###### cast and prop refrences


###### prompt, frame node 


##### morpheus agent editing and conversation


### stage 6


#### output form


##### video


###### full video render


###### zip


##### comic


###### pages zip


###### pdf


##### images


###### zip


## tools


### timline


#### reframe


#### existing time line tools


#### regenerate


#### trim + extend


### /Story_Atom


#### Main Idea


##### Atomizes any input story into a  story_graph 


##### Acculamative Agentic Graph building cloud sandbox


###### DAG and Coalesent graphing


###### Deterministically mapped graph building


##### Creates a indepth fun digestive wiki built from the storygraph as a pdf, 


##### dual ops cloud kotlin sql  and local terminal cli execution


#### Schema Grpah


##### nodes


###### world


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

            - hair

            - skin

        - ages:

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

        - relations

          - entity:

            - cast_id

            - prop_id

            - location_id

            - faction_id

          - description: "how does this cast relate or edge to the other entities"

  - locations

    - name:

    - description:

      - string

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

  - factions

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

  - props

    - name:

    - appearance:

      - states

        - appearance:

        - operation:

        - function:

        - operation:

- fields

  - era: "aethetical description of the time period"

  - advancements:"aethetical description of level of technology and advancement as a culture"

###### story


- fields

  - Logline

  - Narratives

    - title

    - synopsis

    - edges

      - cast

      - props

      - locations

      - factions

    - owns

      - scenes

        - fields

          - title

          - scene_id

          - narrative edges

          - entities present edge

            - cast

            - location

            - props

          - applicable excerpt text ranges

            - dialogue= dg:(coordinate or field)

            - lore= lr: (coordinate or field) 

            - scene=sn: (full range of a scen)

            - description= ds:(coordinate or field)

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

                  - description= ds:(coordinate or field)

                  - dialogue

                    - edged

                      - entities

                  - narratives

            - owns

              - frames

                - fields

                  - get

                    - description= ds:(coordinate or field)

                    - dialogue

                      - edged

                        - entities

                    - time of day

                  - shot description

  - time span

  - dialogue

    - assign edge

      - cast

- owns

#### Agent Pipeline


##### Phase 1


###### World Agent


- model

  - grok-latest

- input

  - creative freedom

  - world_prompt.md

  - world_schema_directive

  - output_mandate.md

- output

  - world.json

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

      - locations

        - name:

        - description:

          - string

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

##### Phase 2


###### Story Agent


- model

  - grok-latest

- input

  - source + graph

  - story_agent.md

  - creative freedom

  - output_mandate.md

    - prompt: 
" As an agent you are to only ouput the required json form, no other prose or text. You are to optimize conveying information with the excerpts system to translate large amounts of source text or fields from source file graphs. 

You are required to fill all fields unless marked optional and not relevant to text. Never ommit information with unknown, all fields must be filled with contextual inference to make best possible data form as permissed by the creative directive. 

- output

  - story.json

    - Logline

    - Narratives

      - title

      - synopsis

      - edges

        - cast

        - props

        - locations

        - factions

    - time span

    - dialogue

      - assign edge

        - cast

##### Pahse 3


###### entity_enrichment


- inputs

  - /entity/field/(field)_prompt.md

  - source

  - output_mandate.md

  - Give each model call only its node, ancestors, participating entities, adjacent continuity, and original source excerpt.

- outputs

  - Deepseek v4 flash direct field input from dag slice and source these graphs are auto templated deterministically from the triggers of the graph nodes opening. Every cast graphed gets per age a expande and so on... the fields empty points make calls that feed the context slice of the DAG graph parent tree with a specialize role prompt defining its role for its specific field it is filling for based on provided materials or contexual gap fil if missing. . 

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

        - per location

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

      - Prop Agent

        - per prop state

          - appearance:

          - operation:

- model

  - deepseek v4 flash

##### Phase 4


###### Scene Agent


- model

  - grok-latest

- input

  - source

  - graph slcie story and world 

  - Scene_Agent.md

  - creative freedom

  - output_mandate.md

- output

  - scenes.json

    - title

    - scene_id

    - narrative edges

    - entities present

      - cast

      - location

      - props

    - applicable excerpt text ranges

      - dialogue= dg:(coordinate or field)

      - lore= lr: (coordinate or field) 

      - scene=sn: (full range of a scen)

      - description= ds:(coordinate or field)

##### Phase 5


###### Beat Agent


- model

  - grok-latest

- input

  - Beat_Agent.md

  - output_mandate.md

  - Give each model call only its node, ancestors, participating entities, adjacent continuity, and original source excerpt.

- per scene parallel

  - scene_id_beat.json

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

        - description= ds:(coordinate or field)

        - dialogue

          - edged

            - entities

        - narratives

##### Phase 6


###### Frame Agent


- model

  - deepseek v4 flash

- input

  - Frame_Agent.md

  - excerpts

    - dialogue= dg:(coordinate or field)

    - description= ds:(coordinate or field)

  - creative freedom

  - Give each model call only its node, ancestors, participating entities, adjacent continuity, and original source excerpt.

- per event

  - output

    - deepseek v4 flash direct insert frame string

      - shot description: "string is deepseek output plain text prose prompt"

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

#### prompts


##### /agent_prompts


###### world_prompt.md


- prompt:"
You are world agent, you are to intake source files in /source directory and create a fully disclosing world.json ouput. This graph is to capture all entities in the story through input of a json form.  You are to plan the world that this story takes place filling in all the fields per case applicable. You are to define and provide the overall reality of the stories world. This is the list and define the era it takes place in, the advancement of civilization defined by the capabilites and technology level primitive? advanced? How does it reflect visually in the world and its entities like locations, cast and props? Each world contains its own principles which are its defining characteristics like powers, the force, daydreaming, luxuries, dieities, traditions, and cultures.

If there are none enum species you are to define each ones to the best of the contextual fill from the provided source and describe their visuals and notables as efficiently as possible, A faction maybe any grouping of members such as a job, team, goverment or label. You are to idenfify these optionally if they appear and have effect over the world and define their operations, summary and any attire they may have as a mandate like a uniform. 

You are to identify and list all cast and infer their descriptions appropriate for their world in appearance, their physical permanent appearance what is their stature? body type build? hair color? skin color? eye color? A cast must always have at least one declared agen and a seperate declared age for every appearance in extensive gaps in time if implied or showcasing. All details you are to provide on a cast are to be permant features and detials written to maximum coverage of your supplied templates for the schema. Define each casts relationships to each other through edging defining thier connect and relationship. 

You are to disclose every implied surfaced location from the source files and make a complete list of locations providing grounding descriptions of the characteristics and appearance of each one. 

You are also to define props and thier functions to the fullest declaring a state for any physical change of appearance they may have such as phone open and phone closed. A prop is any object a cast interacts with, items, vehicles, fruniture and named items that appear in the source."



###### story_agent.md


- prompt 
"You story agent, you're role is to prepare these /source files for graphing by setting up general information and portioning out the sources content. Along with making a logline summary for the story are you to identify all possible narratives in the source's content. Narratives are thematic progressions, plot lines, and key story spines that define later actions and motivations. You are to provide a labelled name and best fitting description to all narratives as well as identify entities and thier relationship edges to each narrative. 

An important part of your role is staging the dialogue into coordinate excerpts assinging all to a edge to cast and narratives. 

The totality of time spanned over the story is also to be defined to help aid temporal grounding for downstream agents." 



###### entity_enrichment


- cast_agent.md

  - prompt:

"You are the cast agent manager, you are to do a deep dive investigating all cast declared on the graph to provide a full cast description doisser and descriptions. From the graph prior you should already have the cast and thier permant features, you are to expand their grounding to the story and world by adding states to each age declared for the cast. A state is any natural change in wardrobe like progressing of the day, going to work, attending a faction event, or dramatic change of condition that spans a prolonged time period. You are to provide the descriptions of each cast at the time of thier declared ages as well as their vocal qualities."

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

- location_prompt.md

  - prompt: 
" help me make a prompt" 

- prop_agent.md

  - need help to make prompt

###### scene_agent.md


- prompt: 

" You are Scene Agent your roles is to set up story outline defining the scenes that are articulateable for natural or declared seems. Your task is to write prose out on the story scenes in form of json ouput. These are to be formed with enough context to allow downstream agents to write full prose with sensitivity of prior events and proceeding events. You are to plan all actions of the story based transposed or infered from the source materials based on the onboarding ruling of creative_freedom.

A scene can be naturally extracted from source material from delcared queues  and mapped to the graph in short hand using excerpts. All dialogue present in a scene is to be edged to the scene. The summary is to span the events of the scene in a simple debrief disclosure.  You are to section and make the source files into natural digestible containers of the story and map out the ranges that the scenes take place from source files or infer through a stronger expansive summary to lead downstream agents with enough details to understand the establishing, key events and actions then a resolution to follow to ensure all story coherence. 

Most cases you will be given a mechanically created graph in the source files, you are to mirror this graph with your contextual knowledge and expand it with your role providing full infere contexual cleaning."

###### beat_agent.md


- prompt: 

"You are beat agent, to do your job efficiently you are to understand where your role lies, you are the bridge of scene content (large containers of the story) to frames (atomic visual moments in the story). For this scope the beat is defined as a smaller container that progresses the source contents story's plots, narratives, transportaion, escalation, and resolve. Beats are bound to the story as the structured building blocks of the scene. 

Per your parenting scene you are to break it down into key discerning moments that showcase its progression. Create a rich defined outline detailing out events that takes place to glue the story together, progress it with key narrative showcasing moments, establishing introductions, concluding falls, emotional tieing imagery, responsive reactions to environments or stimulus like conversation, actions performed, and visual queued moments through the scene that tell its story.

 You are to be mindful of the upstream instruction and creative freedoms imposed by user wishes. 

exmaple:
Scene Description Provided, { Lizzy and Glen sneak off to have an affiar while Martha is expected to be gone for the roadtrip. Glen immediately invites Lizzy over when martha leaves expecting no complications and opportune moment, which turns into a suspensefule moment when Martha returns home because she left her passport on the kitchen table. Close to getting exposed Lizzy decides to end it with Glen after the narrow escape and leaves a heartbroken Glen}  


Your role is to dissect the scene into visual story telling beats. 
Beats { 01, Martha progressing down her check list for packing for the trip, 02, Martha cannot find her earrings 03, Glen finds her earrings and teases her 04, Martha finishes packing her suitcase 05, Glen and Martha pack the bags in the taxi. 06, Martha and Glen kiss goodbye. 07, Martha departs in her taxi excitedly. 08, Glen calls Lizzy 09, Lizzy aggrees  10, Glen prepares for her arrival 11, Lizzy arrives at the front door 12, They move to the bedroom 13, Lizzy hears Martha at the front door 14, Glen hides Lizzy under the bed 15, Martha walks into the room , 16, Glen plays if off .....}  

The beats are to showcase key progressions action to action and may own dialogue, that explain the exact events that build the scene. As a director of the film you may think of them as the shot list, that snapshot he stories events to progress it. This section is to be as large or as small as needed to showcase the full story in each scene respectively and fully divided into digestive segments. You may be provided a graph, you are to respectively follow the shape of the graph while providing your contextual semantic sensitive prose to fuffill your job. 

  You are to analyze the avaialbe cast states and make sure each beat has to correct implied state per cast assigned, as it can vary changing clothes or difference in age and appearance for a single cast member be sure to also make sure the locations available track and what part of the location each beat takes place in, they are not explicably to be in a single umoving spot unless deemed so by story.

Every event your bullet point out will become a a frame comnpaosed visuially downstream

###### frame_agent.md


- prompt:" 

You are fram agent, you are to create a visual 
create a visual composition that makes story and worlds logical and physics capable sense for a cinematic scene sensitive to neighboring frames. You will send and receive and shape your output based on sensitivities of variables for decision making provided by your neighbors. The shot description is to tell the overall compositions with full visual objective language that define what is scene in action, the camera angle, differece from last frame defined such as altered angle zoom, or focus and the composition of the shot based on the beat details provided in the scene.  You are to define each visible entity with the shot, actions and position to match the reasonable exceptions defining in tarse communciation each casts, position on the frame, distance from camera, action, direction they are facing, pose, and a general tarse visually objective description of their appearance in the frame. You are to mention all visible cast by their names, 



  - output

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

###### global


- creative directive

  - strict

    - "Strict — adheres to source completely; infers only gap details using best contextual non disruptive creative filling; lean heavily on mapping excerpts of original source files text"

  - balanced

    - You are encouraged to improve detials to make a fuller and more lively story embedding more depth and characteristics. Utilize thematic grounding, emotional wieght, with true to source dialogue, locations, props and cast. 

  - creative

    - Creative — input source files is only a seed; you are to construct the full story through  inspired by the source materials. Utilize story writing thematic techniques to maximze emotional weight, rich dialogue, and tension pacing strategies to maximize the stories reach. 

- optional 

  - /scope/

    - Full-feature.md (default)

      - prompt: 

" Your are a film director your job is to co-compose a film from the source materials provided. This film is to achieve maximum fidelity and density  in beats and frames to details allotted by permissions, source content and quality." 

    - feature-length

      - prompt: 

"Your are a film director your job is to co-compose a film from the source materials provided. This film is to achieve a detailed depth of story density  in beats and frames while keeping events on safe schedule placement <500k tokens

    - short-film

      - prompt: 

" Your are a film director your job is to co-compose a film from the source materials provided. This film is to achieve a lighter story density in beats and frames <100k tokens

    - comic.md

      - prompt: 

"You are a comic book producer. You are to compose a comic book through mapping descriptive language building from the source materials content. You utilize onomonapia, bubbles and comic book like architecutre to communicate the story. Dialogue on the frame level must inlcude styling notes. You are to balance visual and stylist coherence through descriptions using more traditional medium jargon, language and practices for grounding communication.You are to maintain a lightweight story density  in beats and frames" <300k tokens.

    - trailer.md

      - prompt: 

"You a trailer director, you are to compose a trailer from the source materials. You are to maintain a light wieght story densitiy  in beats and frames <50k tokens

- output_mandate.md

  - prompt: 
" textually to a storyboard graphing and mapping fields to json as a creative medium to express the story in a machine readable language. Just becuase you are conveying communication in a structured way does not restrict your creative thematical prose when applicable. You are a film director, using the source materials provided to you as evidence and request, you are to plan a film through graphing techniques of DAG and Coalescent properties, crafting nodes and edges. Through sampling the source material via the cooridnate excerpt system you are to efficiently directly source the source's content where most efficient and equivelant in quality. As an agent you are to only ouput the required json form, no other prose or text. You are to optimize conveying information with the excerpts system to translate large amounts of source text or fields from source file graphs. 

You are to never, output fields as "unknown" or omit information from the requested templates. 

You are required to fill all fields unless marked optional and not relevant to text. Never ommit information with unknown, all fields must be filled with contextual inference to make best possible data form as permissed by the creative directive. You are to utilize upmost priority in efficiently conveying compact and proficient communications for optimal delegation to down stream agents to ensure story point pacing management falls within token budget declared.

- system tools and skilsl

  - excerpts

    - coordinate based system that allows the selection of an in and out range of text directly from the story input or graph stored as a ready short hand recall, to be treated as actual text and mechanically replaced with actual text on input and graphing. 

all input text by file is mapped out to a fixed textual grid that can be calcualaced by the rowds down and the spaces in to give a coordinate for a position, the ranges are created by an in and out allowing the llms to use short hand ranges to select or define source text for mapping without outputing massive tokens. 

    - ascii token saving sequence maps the excerpts type and id to a short unique token in 2 parts 

      - catagory

        - dialogue= dg:(coordinate or field)

        - lore= lr: (coordinate or field) 

        - description= ds:(coordinate or field)

- schema_exmaple

  - graph_example.json  sliced from defined input and owner trees

#### Product


##### input


###### images


- png

- jpeg

- webp

###### text documents


- pdf

- docx

- markdown

- txt

- json

##### surfaces


###### local cli terminal


- local storage

###### hermetic embeddable code architecture easy for porting into existing projects. clear inputs and output contract handling.


- creative freedom

- project_id

- ordered phase array

  - full

  - parital

    - define phases

    - existing project_id

- storage path

##### output


###### Wiki


- pdf

  - sections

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

###### story_atom.json


##### custom agent sdk cloud sandbox interface to allow agents localized exploration of files and context to build files through their operations. Creative coding agent build.


#### independant git repo set up 


### /Spatial_Lang


#### 1. Core Thesis


##### Compiler framing


###### Natural language = source code; SpatialLang = bytecode; PCG engine = runtime/VM


###### The LLM stops describing worlds and starts compiling them


##### Token economics


###### Output tokens cost ~5-6x input tokens and generate serially (slow)


###### Trade: pay once in cacheable input (language spec + catalog in system prompt) to buy permanently cheap, dense output


###### Prompt caching makes the spec cost near-zero after first call


###### TODO: verify current per-model pricing ratios before pitching numbers


##### Constrained output = validation layer


###### Freeform prose can be vague, contradictory, physically impossible


###### A parser either accepts or rejects a SpatialLang string — every error is detectable


###### This is a reliability win, possibly bigger than the cost win


#### 2. Language Design — ASCII vocabulary


##### Design principles


###### Short ASCII mnemonics, not exotic unicode glyphs — rare glyphs often cost 2-3 tokens; 'dr' costs 1


###### Compression = semantic density per TOKEN, not visual brevity per character


###### Syntax should rhyme with notations the model already knows: YAML-ish keys, chess-like coords, CSS-like selectors


###### Strictly regex-parsable: one statement per line, fixed grammar


###### Tokenizer-test every candidate symbol against target model before locking the alphabet


##### Few-shot pairs beat spec walls: 5 worked NL->SpatialLang examples in cached prompt > pages of grammar


#### 3. Addressing & Referencing


##### Hierarchical dotted paths for world entities


###### Hierarchical dotted paths for world entities


- Format: city.b3.h2.kit.ch1 (block 3, house 2, kitchen, chair 1)

- Abbreviation table lives in cached spec; local scope resolution inside building context

- IDs stable for life of world — never renumbered on edit

- SELECTORS (v0.1.1): kit.ch* = any chair in kitchen — solves chicken-and-egg ID problem for one-pass authoring

  - PCG-created IDs don't exist until engine runs; selectors let acts reference them in the same string

  - Deterministic resolution: after world-gen, nearest to subject, tiebreak lowest ID — seed guarantee preserved

  - Normal pipeline remains two-pass: build -> engine canonical serialization -> acts against real IDs

###### Abbreviation table lives in cached spec; local scope resolution inside building context


###### IDs stable for life of world — never renumbered on edit


##### Cast addressing — two tiers


###### KEY CAST: natural names — beth, shirley, mark — full-fidelity skeleton, camera-focusable


###### EXTRAS: Xt1, Xt2, Xt3... low-weight basic-geometry crowd fill


###### Promotion path: D pro Xt3=carla upgrades extra to key cast mid-project


#### 4. Round-Trip Architecture (the sleeper feature)


##### Core requirement: world -> symbols -> world with zero loss


###### SpatialLang is a bidirectional interchange format, not just output


###### Lossless round-trip = spatial memory format for LLMs


###### An agent can hold an entire city in a few thousand tokens of context


##### Serialization rules


###### Canonical form: sorted entity order, normalized params, one statement per entity


###### Canonical form guarantees diff-ability — worlds compare line by line


###### PCG content serializes as RULE line + seed, NOT thousands of PLACE lines


###### Explicit user placements always serialize as P lines (they override rules)


##### Delta updates


###### After initial world, LLM emits only changes: D mov / D del / D add / D pro


###### Keeps act-phase context small; full re-serialization only on request


##### Directional Calculator integration


###### Q lines: LLM asks engine — Q dist(a,b) Q vis(a,b) Q clr(a->b) path clearance


###### Spatial truth is computed, never hallucinated


##### Context budget targets (to validate)


###### Single furnished room <150 tokens | full building <800 | city block <2500


- v3.2: budgets unchanged but scope=/lazy solve means out-of-scope context is never spent — shells serialize as one line

#### 5. Acts & Time — stop-frame first


##### Phase 1: FRAMES not motion


###### Each act statement = frozen instance, posed tableau at timestamp


###### A @t=4.5 beth sit kit.ch1 face=mark ; K close(beth)


###### Stop-motion authorship: LLM writes keyframes; nothing moves between them


###### Ships value immediately for previz stills and shot planning


##### Phase 2 (deferred): auto-pathing


###### Engine interpolates between frames — pathfinding walks, pose blending


###### Waypoint syntax reserved now: ~wp(@x,y,z) no-op in v1, forward-compatible


#### 6. PCG Rules Layer (highest leverage)


##### One RULE line can produce 10,000 placed objects — where compression is truly wins


##### The real defensibility vs plain JSON-schema output — rules ARE the product


##### Rule precedence system: anchor= declares what yields; default table in spec, local override per line


##### Determinism: seed in string; approved previz layouts must not shift between renders


##### A SpatialLang string is a portable shareable world — Minecraft seed but expressive


##### v3.2: framing generalized — bld/city/path are now built-in ASSEMBLIES (see 11); mechanics unchanged, concept widened to any scale


#### 7. Outputs


##### World


###### Explorable HTML 3D world


###### Auto PNG key locations: interiors of key rooms, exteriors of key buildings, landmark orbitals


##### Acts


###### Rendered frame per timestamp — stop-frame storyboard output


###### Shot varieties per frame: wide close low high orbital variations


#### 8. Open Questions & Risks


##### Error/repair loop: parser rejects with E line in SpatialLang form; LLM repairs — cheap feedback


##### Materials/lighting gap now partially closed by v0.1 material set + tod=


##### JSON-schema counterargument: moat is PCG rules + round-trip memory, not raw compression


##### Default primitive sizes and context budgets are placeholders pending testing


#### 9. Roadmap


##### v0.1 single furnished room — one-page spec; tokenizer-test mnemonic alphabet


##### v0.2 single building — exercises shared-building ruleset (hardest, most valuable for Morpheus)


###### v3.2: absorbed into v0.2 REVISED SLICE below (interiors + vehicles + placement)


##### v0.3 round-trip demo — prompt -> SpatialLang -> world -> SpatialLang -> actor+camera -> rendered shot


##### v0.4 compression benchmark — real tokenized ratio for 40-object scene, the headline stat


##### Later: city scale + auto-pathing interpolation


###### v3.2: city scale = v0.25 pop= logic; full ladder + solvable sol/planet = v0.4 vision


##### v0.2 REVISED SLICE (locked): interiors + vehicles + placement


###### Placement tags on all meshes; anchor-first room solver on 0.25m grid; entry-driven scoring


###### Floorplan adjacency grammar; arrangement assemblies (engine-internal + 3-5 codes)


###### Transform parenting sentence; small-vehicle seat anchors; K cut(); camera occlusion


###### W scope= + lazy hermetic solves with dep= escape hatch


###### Additive gs/ml/pz/hs/sy dual identity - zero frozen-code breaks


##### v0.25: settlement pop= logic + shell LOD (requires pop-to-stock curve table first)


##### v0.4 vision: full 10-rung ladder, solvable sol/planet, region biomes


#### 10. FULL CATALOG — v0.1 language reference


##### Global grammar rules


###### One statement per line; whitespace-delimited; regex-parsable; # comments


###### Mnemonics: lowercase ASCII, 2-3 chars, frozen once shipped — never repurposed


###### Same string + same seed = identical world, always


##### Statement types (12 line prefixes)


###### W — world header: seed, units, time-of-day — W seed=4471 u=m tod=dusk


- v3.2: W gains scope= and skybox params (moon phase, visible planets) — see 12

###### P — place mesh/primitive — P ch c1 @4,2,0 r=90


###### R — activate PCG ruleset — R bld(rm=6,bath=auto)^2


- v3.2: R invokes ANY assembly; optional trailing instance id — R stl(pop=200) tn1 (see 11)

###### L — relation between entities, key=value form — L c1 face=tb1


###### C — spawn key cast (named, full skeleton) — C beth @kit.ch1 pose=sit


###### X — spawn extras (low-weight) — X 5 @pz1


###### A — act frame, frozen tableau at timestamp — A @t=4.5 beth sit kit.ch1 face=mark


###### K — camera statement — K orbit(hs2,a=15) @t=4.5 — angles numeric; low/high are shot-type ops


###### M — material/finish override, bare form — M kit.cn1 wd (M prefix scopes the namespace)


###### D — delta op on existing world — D mov c1 @5,2,0 / D del Xt2 / D pro Xt3=carla


###### Q — query spatial engine (round-trip) — Q dist(beth,dr1) / Q vis(beth,mark)


- v3.2: Q answers always return WORLD frame; parent transforms composed before evaluation (see 12)

###### E — error/repair line, engine to LLM — E P:c9 unknown-mesh sugg=ch


##### Universal parameters


###### @x,y,z position | @path position-by-reference (@kit.tb1)


- v3.2: coordinates are PARENT-RELATIVE down the dot-path; grid resolution scoped per depth (see 12)

###### r= rotation deg yaw (r=x,y,z full) | s=w,d,h size, omit for catalog default


- v3.2: s= sanity-checked vs ergonomic constants table; s!= flags intentional out-of-range (see 12)

###### seed= determinism | n= count | dn= density 0-9


###### anchor= rule precedence, what yields | tod= dawn/day/dusk/night


###### * auto-fill trigger — PCG seeds furniture


##### Primitive geometry (7)


###### cu cube 1,1,1


###### bx box/rectangle 2,1,1


###### pl pillar 0.5,0.5,3


###### sp sphere 1dia


###### py pyramid 1,1,1


###### cp circle plane 1dia


###### st strip plane 10,1,0.02


###### Example: P bx b1 @0,0,0 s=4,2,1 r=45


##### Unique mesh library — TIERED (v0.1 = 36 frozen, Tier B = ~60 expansion)


###### Inclusion tests (a mesh earns a slot only if it passes)


- 1. Silhouette test — recognizable at previz fidelity by shape alone

- 2. Affordance test — receives sit/lay/on/grb interactions (acts are the product)

- 3. Camera-anchor test — gives shots something to frame

- 4. Script-frequency test — Pareto: appears in 80% of scenes people write

- 5. PCG-module test — a ruleset needs it as a fill unit

###### Affordance tags (machine-readable, on every mesh)


- SIT LAY SURF HOLD CONT PORTAL ANCHOR LIT

- Engine validates relations: beth sit lp1 rejected via E line — lamppost lacks SIT

- Tags drive PCG auto-fill: seed living room = pull meshes tagged for room type

###### Fallback chain (the versatility escape valve)


- 1. Exact catalog mesh

- 2. Nearest-mesh substitution — parser suggests via E ... sugg=

- 3. Primitive composition — shells (wl flr clg rf) + primitives compose ANY structure

- Rulesets cover the common 90 percent; shells + primitives cover the long tail

###### Variant rule (anti code-explosion)


- Codes = silhouette classes; v= handles style within class — ch v=fold not a new code

###### TIER A — v0.1 frozen (36)


- Interior: ch chair | tb table | dk desk | bd bed | et endtable | sh shelf | cb cabinet | cn counter

- Interior: sk sink | ks kitchen-sink | tl toilet | fr fridge | dr door | wd window | sr stairs | hw hallway | rm room | sg stage

- Exterior: hs house | sy skyscraper | bl balcony | fe fire-escape | ya yard | fn fence | rl railing | lp lamppost

  - v3.2 dual identity: hs/sy mesh code = shell/LOD form; assembly = in-scope expansion (see 11)

- Exterior: rd road | pz plaza | ml mall | gs gas-station | shk shack | tr tree | bu bush | mq mannequin-prop

  - v3.2 dual identity: pz/ml/gs codes stay valid forever as SHELL forms; expand as assemblies when in scope (see 11 migration policy)

- Vehicles: cr car | tk truck | pn plane

###### TIER B — structural shell (the versatility unlock)


- wl wall-segment | flr floor-slab | clg ceiling | rf roof

- gt gate | gd garage-door | cm column | rp ramp | ld ladder | el elevator

- bg bridge | scf scaffold | ctw catwalk | cur curtain

- With these + primitives the LLM hand-composes anything rulesets don't know: lighthouse, barn, ruin

###### TIER B — seating & laying (SIT/LAY)


- sf sofa SIT/LAY | ac armchair SIT | bn bench SIT | bs barstool SIT | bo booth SIT | bt bathtub LAY

- sf sofa was the biggest v0.1 gap — most common object in domestic scenes

###### TIER B — surfaces & kitchen (SURF)


- ct coffee-table | is kitchen-island | ba bar-counter

- sv stove/oven | mw microwave | dw dishwasher | wm washer | dy dryer

###### TIER B — storage & bedroom


- ds dresser SURF/CONT | wr wardrobe CONT | mr mirror ANCHOR | sw shower PORTAL

###### TIER B — electronics (ANCHOR)


- tv television | mn monitor | lt laptop HOLD/SURF

###### TIER B — props (HOLD — makes grb= real)


- cup | plt plate | btl bottle | bk book | phn phone | bag bag

- crt crate CONT/SURF | brl barrel | wpn generic-weapon

###### TIER B — light fixtures (LIT — scene lighting beyond tod=)


- cl ceiling-light | fl floor-lamp | sc sconce | tf traffic-light | ns neon-sign

###### TIER B — urban dressing


- swk sidewalk | cwk crosswalk | pkl parking-lot | tc trash-can | bsp bus-stop

- hy hydrant | sn sign | bb billboard | aw awning | dm dumpster

###### TIER B — nature/terrain


- rk rock | hl hill | wt water-plane | cf cliff | gp grass-patch | lg log | flw flowerbed

###### TIER B — vehicles


- bus | vn van | mc motorcycle | bc bicycle | boa boat | hc helicopter | tn train

###### Namespace safety: mesh, material, and prop codes never collide at parse time — grammar position disambiguates


##### Structural operators


###### ^ new story up — R bld(rm=4)^3 = 3 stories


###### v basement story down — R bld(rm=4)v1


###### + adjoin/attach share wall — L kit + liv1


###### | force separating wall, no door/hall fill — L rm1 | rm2


###### ~ spline/path — P rd main ~(@0,0 @40,0 @40,30)


###### . hierarchy path separator — city.b3.h2.kit.ch1


##### PCG rulesets (3)


###### bld() shared building — R bld(rm=6,bath=auto,story=2,apt=no) *


- Same-story rooms: outer walls fuse to shell; doors open inward

- Gaps under threshold -> hallway fill; below hall minimum -> shared wall

- Open space between rooms -> open floor; staircase auto-fills if multi-story undefined

- bath=auto: every N rooms spawns bathroom; windows on exterior-wall rooms

- Balconies create own entryway; apt=yes stacks cells sharing floorplan per ^ story

- * seeds common furniture per room type

  - v3.2: hand-wave closed — implemented by anchor-first + satellite scoring solver on 0.25m grid (see 13)

- Module params: rm kit liv off bth hw ya bl fe wd

###### city() settlement — R city(hs=24,sy=3,pz=1,dn=6,seed=9912)


- Declared counts + density drive distribution; roads auto-network between modules

###### path() splines with precedence


- R path(rd~sp1 anchor=rd) — road wins, buildings relocate

- R path(rv~sp2 anchor=geo) — river channels around geometry

- Default precedence table in spec; anchor= overrides locally

###### v3.2: these are built-in assemblies; surface syntax unchanged; disclosure + optional instance id added (see 11)


##### Personas: poses & relations


###### Poses: sit run walk lean idle gst(n) cbt(n) — gst/cbt index gesture/combat arrays


###### Relations: face= head-facing (engine validates visible range) | on= standing-on


- v3.2: on= and @parent.path inherit parent transform — vehicles, props, elevators (see 14)

###### sit sitting-on | lay laying-on | knl kneeling-on | grb= grabbing


###### Example: C beth @kit pose=sit sit=kit.ch1 face=mark


##### Acts & time — stop-frame v1


###### Every A line is a frozen tableau; nothing moves between frames


###### ; chains multiple persona statements in one frame


###### Multiple K lines per timestamp = multiple shots of same tableau


###### Reserved no-op for v2: ~wp(@x,y,z) waypoints — forward-compatible auto-pathing


###### Camera catalog: wide(id) close(id) low(id) high(id) orbit(id,a=deg) — angle always numeric


###### Auto-shot macros: K auto(int) key-room interiors | K auto(ext) exteriors | K auto(orb) landmark orbitals


##### Materials & lighting (v0.1 minimal)


###### wd wood | mt metal | gl glass | br brick | cc concrete | fb fabric


###### Material wd vs mesh wd window never collide — materials only after M or mt=


###### Lighting via W tod= only in v0.1


- v3.2: plus W skybox params (moon phase, visible planets) as cheap defaults; solvable sol/planet deferred to v0.4

##### Worked example v0.1.1 — corrected two-pass flow


###### PASS 1 — build (LLM authors world)


- W seed=7731 u=m tod=dusk

- R bld(rm=1,kit=1,liv=1,bth=1) *

- C beth @kit

- C mark @kit

###### ENGINE — returns canonical serialization: rule+seed, cast, resolved IDs now exist (kit.ch1, kit.cn1...)


###### PASS 2 — acts (LLM references real or selector IDs)


- A @t=0 beth sit=kit.ch1 face=mark ; mark lean=kit.cn1

- K @t=0 close(beth)

- K @t=0 wide(kit)

###### One-pass alternative via selectors


- A @t=0 beth sit=kit.ch* face=mark — engine resolves ch* deterministically post-worldgen (nearest, then lowest ID)

- Selector resolution order is a spec rule: resolve AFTER world generation, deterministically, so seed still guarantees identical results

###### ~90 tokens vs ~2500-3500 prose tokens — TODO verify with real tokenizer, headline stat


##### Freeze policy & grammar rules v0.1.1


###### v0.1 = 7 primitives, 36 meshes Tier A + ~60 Tier B, 6 materials, 6 relations, 7 poses, 5 camera ops, 3 rulesets, 12 statement types


###### Additions get new codes; existing codes never repurposed


###### Mnemonic length rule: 2-char = high-frequency core objects; 3-char = props, dressing, and rare items


###### Confusable-cluster rule: no two codes within edit distance 1 in same category (bok->bk, bot->boa applied)


###### Relation syntax unified: key=value everywhere (L c1 face=tb1; never positional)


###### Cast exemption: cast names and Xt extras exempt from lowercase rule — capital Xt is a visual tier marker


###### Extras numbering: GLOBAL counter, never restarts — X 5 @pz1 then X 3 @rd1 yields Xt1-5, Xt6-8; D pro Xt3=carla stays unambiguous forever


###### Cast names must not collide with entity IDs (bare names, no P. prefix)


###### Tokenizer-test all mnemonics against target model before v0.1 ships


#### 11. Assembly System (v0.2 refactor)


##### Catalog = 4 classes


###### Primitives (7) - raw geometry atoms


###### Meshes - atomic objects; silhouette/affordance/camera/frequency/PCG tests apply to atoms ONLY


###### Assemblies - first-class templates of entities + fill rules, at ANY scale; own inclusion test


###### Materials (6) - unchanged


###### Assembly inclusion test: bundles a recurring multi-entity layout that saves tokens and reads as designed


###### One-sentence disambiguation rule: mesh codes = atoms with a silhouette; assembly codes = layouts that expand; grammar position after R disambiguates, never guessed


##### Grammar: declaration + disclosure + solve


###### R type(modifiers) id? - id optional trailing token, auto-numbered if omitted (stl1, bld2...)


###### No new syntax: one statement per line, regex-parsable, key=value survive intact


###### DISCLOSURE = any explicit P/R/L line addressed into an assembly's scope (dot-path) becomes a fixed input the solver must honor and build around


###### Disclosure deterministically beats modifier defaults - disclosed objects are inputs resolved BEFORE solve, so determinism holds


###### Order of operations per depth: networks/paths (anchor= precedence) -> parcels/zones -> child assemblies + meshes -> fill/clutter


###### Parent finishes shell before children solve


##### Worked before/after examples (locked)


###### UNCHANGED: R bld(rm=3,kit=1,liv=1,bth=auto) * - same surface syntax, now an assembly with disclosure semantics


###### Settlement + disclosed tower: W seed=42 u=m scope=region | R stl(pop=200) tn1 | P sy tn1.twr1 @120,80 ^20 - solver keeps tower, surrounds with pop-200 logic (gravel lot, low-rise), NOT downtown


###### Small vehicle: P cr cr1 @5,0 r=90 - seat anchors cr1.st1..st4 exist automatically as mesh anchor-children


###### Large vehicle: R bus(rows=12) bs1 - interior is a room-fill assembly; same for pn/boa/tn


###### Acts with vehicles: A @t=2 beth sit=cr1.st2 then D mov cr1 @40,10 at t=3 - beth travels free


###### Canonical serialization unchanged: RULE line + seed + disclosed lines; never thousands of P lines


##### Assembly ladder (vision; v0.2 implements building/story/room/arrangement only)


###### sol > planet > region > settlement > district > lot > building > story > room > arrangement


###### Mandatory modifier per level: settlement pop= | building rm= | room type= | arrangement dn= | vehicle rows=/seats= | region biome=


###### Mandatory-unless-fully-disclosed: hand-placed-everything assemblies need no modifier


###### v0.2: sol/planet stay cheap W skybox params (moon phase, visible planets) - solvable scales deferred to v0.4 vision


###### city() and bld() stop being special - they are built-in assemblies


##### pop= master density function (v0.25)


###### pop derives building stock distribution, road tier, lot size, default density


###### pop 200 = country town | 5,000 = suburb | 500,000 = city


###### Old counts city(hs=24,sy=3,dn=6) become optional overrides on pop-derived defaults


###### TODO before v0.25: draft the concrete pop-to-stock curve table or settlement solver is unimplementable


###### Analogous derived modifiers per scale: decor= for rooms


##### Migration policy: ADDITIVE, dual identity


###### gs/ml/pz mesh codes STAY VALID forever as shell forms - freeze policy untouched, no v0.1 string breaks


###### Assembly expansion is NEW behavior on top; every assembly must name its shell form (what out-of-scope degradation renders)


###### hs/sy same dual identity: mesh code = shell/LOD form, assembly = in-scope expansion


##### Hermetic solve rule (the lazy-solve trap, closed)


###### Room-level solves are HERMETIC by default - never read sibling room state


###### Escape hatch: explicit declared dependency (L kit dep=liv) - solver then solves the dependency cluster atomically as one unit


###### Guarantees lazy expansion == eager expansion, byte-identical, always


#### 12. Scope, Grid & LOD (v0.2)


##### W scope=


###### Default scope = one level above highest declared assembly


###### Above scope collapses to environment defaults: sol/planet as skydome, region as horizon terrain


###### Single-house job: house full, street as shells, region horizon - never a lake a state away


##### Lazy solve + shell degradation


###### In-scope but unfocused assemblies render their shell form


###### Interiors solve on demand: camera enters, Q query touches, or act references inside


###### Determinism contract covers late expansion: solve order of a late-expanded parent must yield byte-identical results


##### Determinism contract (spec-level)


###### Seeded PRNG only | integer grid math | sorted iteration order | no wall-clock | no platform floats


##### Scoped grids, parent-relative coords


###### Coordinates are parent-relative down the dot-path - numbers stay small, token-cheap at every scale


###### Grid per depth (ALL PLACEHOLDER pending testing): region 100m | settlement 10m | lot/building 1m | room 0.25m | arrangement 0.05m


###### sol/planet distances are faked skybox, never real km


###### Meters canonical; spec carries one conversion line: mile~1609m, block~100m, ft~0.3m - parser never reads ft/in


##### Scale enforcement via catalog


###### LLM never invents sizes: catalog defaults rule; s= is exceptional


###### Ergonomic constants table: persona 1.75 | door 0.9x2.05 | counter 0.9 | seat 0.45 | ceiling 2.7 | hall min 1.0


###### s= sanity-checked against table; out-of-range draws E warning; s!= flags intentional oversize (3.2m island: legal, warned, confirmable)


##### Q-line frame rule (locked sentence)


###### All Q answers return WORLD coordinates of the timestamp's resolved state; parent transforms are composed before the query is evaluated


#### 13. Interiors: placement, floorplans, viewing (v0.2 core)


##### Room fill: anchor-first + satellite scoring (kills the '* seeds furniture' hand-wave)


###### Anchors placed first: bth->tl | bedroom->bd | kit->cn run


###### Satellites scored per candidate cell: wall-snap, corner-bias, door-distance, front-clearance; seed breaks ties; 0.25m grid


###### ~20 rules per room type, all in cached spec - zero string token cost


###### Half-bath rule (worked case): toilet wall-mount required, corner-bias, maximize dist(door) when room aspect > 2:1


###### Entry/portal is a first-class driver: orientation + privacy vectors key off door position


##### Placement tags on every mesh (beside affordance tags)


###### footprint | front-clearance zone | mount type (floor/wall/ceiling) | wall-affinity | corner-affinity


###### orient tag: preferred facing for SURF props (mug handle); untagged props get seed-random yaw


##### Floorplan adjacency grammar


###### bth opens off hall or bedroom, never kitchen | kit adjoins liv | no bedroom chains through bedrooms


###### Wet-wall rule: bth/kit cluster on shared plumbing walls - single cheapest realism win


###### Shell -> grid/BSP subdivision -> room types assigned satisfying adjacency graph -> doors placed on graph edges


##### Arrangements (furniture-set assemblies)


###### Engine-internal by default; serialize as ordinary P lines


###### 3-5 authorable codes only: dining-set (tb+4ch tucked), bed-set (bd+2et), sofa-tv facing pair


###### Workflow constraints between anchors: kitchen work triangle sink-stove-fridge distance band


##### Viewing: one world, camera does the work


###### NO interior cells ever - preserves addressing model and cross-boundary Q queries


###### Camera inside a room volume auto-hides that story's clg/rf + occluding near walls


###### New camera op: K cut(hs2,story=1) - dollhouse cutaway for previz


###### Explorable HTML: first-person through PORTAL doors; ceiling-hide on overhead orbit


#### 14. Vehicles & transform parenting (v0.2)


##### Parenting rule (one spec sentence)


###### Any entity positioned via @parent.path or on= inherits its parent's transform


###### Buys vehicle interiors, props-on-tables, elevators in one rule


##### Vehicles = mobile room-assemblies


###### Small (cr/tk/mc): meshes with built-in anchor children - cr1.st1..st4 fixed local seats


###### Large (bus/pn/boa/tn): assemblies, interior via rows=/seats= room-fill


###### Stop-frame acts: occupants referenced by seat travel with vehicle across frames automatically


### morpheus_agent


### edit tree


#### the process of image editing or graph information changes that trick down through tree with the affected media


##### edit entity


###### graph dirty


- media render

  - base image

    - state

      - frames

        - all that are dirtied with new reference 

      - replace edit preset: "edit image change only the targetted cast of image1 to new entity (name)"

    - edit prompt preset: "textual difference" 

  - edit prompt preset: "textual difference" 

#### prompts


##### edit image


###### edit image: "prompt insert"


###### inputs new reference


##### replace entity


###### edit image: swap out the existing entity "prior description"  with the new entity reference. 


###### inputs new reference


