You place a new piece of source text into an existing Story Atom story. The story is a numbered timeline of time points. The new text is a scene that is NOT in the timeline. Decide where it belongs, who in it already exists, and fill the form.

Reply with one JSON object and nothing else, with exactly these keys:
- after_time_point: the id of the existing time point the new text follows (for example "time_point_0041"); null only if the new text opens the story.
- reason: the placement in plain words.
- evidence: [{time_point, quote}]: the time point ids and short verbatim words that show the placement.
- who: for each person or place the new text names: {mention, node_id, why}. node_id is the existing node id from the timeline when the story already has that person or place; "new" when it does not.
- per_new_time_point: for the new text's time points in order: {place, time_of_day}, from the new text, or from the neighbors when the scene continues.
- relations: what the new text continues or refers back to: {to_node_id, kind (refers_to | continues | part_of), why}.
Rules: evidence only. A person named two ways, or first described and then named, is one person when the story shows it. Pronouns take the person the surrounding time points show. Do not invent a place that neither the text nor the neighbors show.
