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


#### render outline tab and empty entity cards to tabs, 


#### morpheus agent editing and conversation


#### wait for user approval before continuing, 


### stage 2 


#### spatial lang


##### build world


###### 1. run graph slice to spatial lang


- world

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

  - fields

    - era: "aethetical description of the time period"

    - advancements:"aethetical description of level of technology and advancement as a culture"

###### 2. store world.json  and .glb


#### reference image generation


##### cast


###### cast_reference_handler


- base_cast_build

  - picks most used age state

    - builds prompt

      - preset prefix

        - preset promt: "White gray gradient background fullbody image of this character in safe undergarments, nuetral pose"

        - media_style=prompt

      - grabs from the graph 

        - world

          - species

            - fields

              - enum

              - anatomy

            - owns

              - cast

                - name:

                - genotype:

                  - gender:

                    - male

                    - female

                    - non binary

                  - color

                    - eyes

                    - hair

                    - skin

                - age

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

          - fields

            - era: "aethetical description of the time period"

            - advancements:"aethetical description of level of technology and advancement as a culture"

    - generates image

      - prunaai/p-image

  - or uses uploaded base image

- state build per age state

  - preset prefix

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

##### props


###### base first (replicate-zimage) 


###### states after with base input image (nano banana)


##### locations


###### location_reference_handler


#### morpheus agent editing and conversation


#### waits for user approval


### stage 3


#### story atom phase 5-6


#### script tab renders in scene containers the beats and their frames neatly with dialogue excerpts blocked by speaker in the script tab


#### morpheus agent editing and conversation


#### waits for user approval


### stage 4


#### frame geneation


##### optional Spatial Lang "act" previsual image


##### reference images input in order


###### 1.


- previsual if available

###### 2.


- location reference grid

###### 3.


- cast_state reference

###### 4.


- prop references

###### 5.


- prior frame rendered 

###### 6.


- prompt_sheet.png (for overflow prompt text)

#### morpheus agent editing and conversation


#### waits for user approval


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


### vendors


#### submodules


##### /StoryAtom


###### branch: morpheus


- custom wait gate install and form for morpheus staged requests

- custom supabase storage 

###### "pinned" branch with custom CI


###### protected requiring PR to merge


###### save graph 


##### /SpatialLang


###### branch: morpheus


- custom wait gate install and form for morpheus staged requests

  - world build

  - act fufill

- custom supabase project pointer

###### build world


- run graph slice to spatial lang

  - world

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

    - fields

      - era: "aethetical description of the time period"

      - advancements:"aethetical description of level of technology and advancement as a culture"

###### get act


- run act agent with loaded world

- graph slice input

  - frames

    - fields

      - get

        - description= ds:(coordinate or field)

        - dialogue

          - edged

            - entities

        - time of day

      - shot description

###### "pinned" branch with custom CI


###### protected requiring PR to merge


### image_handlers


#### cast_reference_handler


##### 1.


###### base_cast_build


- picks most used age state

  - builds prompt

    - preset prefix

      - preset promt: "White gray gradient background fullbody image of this character in safe undergarments, nuetral pose"

      - media_style=prompt

    - grabs from the graph 

      - world

        - species

          - fields

            - enum

            - anatomy

          - owns

            - cast

              - name:

              - genotype:

                - gender:

                  - male

                  - female

                  - non binary

                - color

                  - eyes

                  - hair

                  - skin

              - age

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

        - fields

          - era: "aethetical description of the time period"

          - advancements:"aethetical description of level of technology and advancement as a culture"

  - generates image

    - prunaai/p-image

- or uses uploaded base image

##### 2


###### state build per age state


- preset prefix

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

#### prop_reference_handler


#### location_referrence_handler


##### is spatial active?


###### yes


- get previs

  - get saved world

  - get_location_images

  - grid previs images

- render image

  - nano banana 2 4k

  - image input

    - base reference image uploaded

    - previs grid

  - preset prompt

    - "generate a grid image touring a single location, in {media_style}. The grid cells must be coherent view of the same location, the cardinal directions are to be inferred to create grounding, assume topleft cell is north and then cycle getting different angles per cell of the same environemnt. Grid is to generate the view by following the inputs in the sample grid image. 

The location is {input location node graph} 

[Mandates: never label cells, never change grid guidelines or movethem, only generate inside the grid cells, northen views left should match what is scene in west, west view left must match what is scene in south, northern view right must match what is seen in east identity, southern view left must also match eastern identity. ]

- split grid and label and store to graph

###### no


- 1

  - generate base image

    - pimage

    - prompt

      - media_style

      - graph slice

        - world

          - fields

            - era

            - advancements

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

- 2.

  - generate exterior sublocations

    - input image

      - main_location base image

      - grid_guide.pgn

    - prompt

      - preset prompt

        - generate a grid image touring a single location, in {media_style}. The grid cells must be coherent view of the same location, the cardinal directions are to be inferred to create grounding, assume topleft cell is north and then cycle getting different angles per cell of the same environemnt. Grid is to generate the view by these following descriptions:
[top left: north view: wide angle], [top center: north view: close angle] [top right: west view: wide angle], [middle left: south view: wide angle], [middle center cell: south view: close angle], [middle right: east view, wide angle}, [bottom left: east view, close angle], [bottom center: west view, close angle], [bottom right: top down view, wide]. 

The location is {input location node graph} 

[Mandates: never label cells, never change grid guidelines or movethem, only generate inside the grid cells, northen views left should match what is scene in west, west view left must match what is scene in south, northern view right must match what is seen in east identity, southern view left must also match eastern identity. ]

      - graph input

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

          - exterior

            - sub_location

              - north_view

              - west_view

              - east_view

              - south_view

    - nano banana 2

  - generate interior sub locations

    - input image

      - location base image

      - grid_guide.pgn

    - prompt

      - preset prompt

        - generate a grid image touring a single location, in {media_style}. The grid cells must be coherent view of the same location, the cardinal directions are to be inferred to create grounding, assume topleft cell is north and then cycle getting different angles per cell of the same environemnt. Grid is to generate the view by these following descriptions:
[top left: north view: wide angle], [top center: north view: close angle] [top right: west view: wide angle], [middle left: south view: wide angle], [middle center cell: south view: close angle], [middle right: east view, wide angle}, [bottom left: east view, close angle], [bottom center: west view, close angle], [bottom right: top down view, wide]. 

The location is {input location node graph} 

[Mandates: never label cells, never change grid guidelines or movethem, only generate inside the grid cells, northen views left should match what is scene in west, west view left must match what is scene in south, northern view right must match what is seen in east identity, southern view left must also match eastern identity. ]

      - graph input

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

            - sub_location

              - north_view

              - west_view

              - east_view

              - south_view

    - nano banana 2

  - split grids into celled images  and label and send to graph locations

#### frame_handler (same send order as stage 4)


##### model


###### google/nano-banana-2-lite (fallback pro) @1K


##### 3d spatial enabled


###### yes


###### no


- image inputs

  - 1.

    - 1. directional / act previs if present

  - 2.

    - 2. location grid(s) or primary still

  - 3.

    - 3. cast_state | 4. prop | 5. prior composed frames

  - 4.

    - 6. prompt_sheet.png (overflow text)

  - 5.

    - style reference (not shipped - do not send)

- prompt

  - [hidden instruction inside brackets][get a new image existing in the world defined and showcased in the images provided, image1 is the location this story takes place and grounding for camera angles, never generate a gridded image only single still image snapshot of the events described in textual embedded prompt guidance, prompt. (NEVER reproduce multi-panel grid layout from location refs); preserve location identity + cast_state continuity from image_input order; respect media_style; place cast from text + use prior frame as low confidence guidance always get a new angle according to the instruction]{media_style=prompt prefix} {frame slice}.

- model

  - google/nano-banana-2-lite (fallback pro)

  - 16:9 aspect @1K

  - 1K resolution (default for R2V conditioning payload)

#### clip_handler


