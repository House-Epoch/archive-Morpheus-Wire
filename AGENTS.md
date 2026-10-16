# Morpheus Wire agent entry contract

## Mandatory project entry, every new conversation

Before any project-specific graphing, source ingestion, cast work, reference planning, director boards, or video operations:

1. Invoke `open_workspace` **without a project_id** to present the actual Morpheus Wire project selector/library in the connected host. Do not replace it with a homemade button list, generated UI, image search, or prose-only imitation.
2. Read the available projects from that result. Ask the person to **select an existing project or start a new project**. If the conversation supplies a clearly named new work and the library is empty, proactively suggest creating that project. Create it when requested or clearly authorized, using `create_project`; never silently assume a project exists.
3. Open the chosen or newly created project using `open_workspace({ project_id, tab: "graph" })`. Keep its returned `project_id` as the sole active project for this conversation until the person switches projects.
4. Only then proceed with source registration, vault graph, story references, boards and media. Uploaded source images are canonical candidate references, not authorization to substitute random web imagery. Preserve provenance and await any necessary reference approval.
5. If the workspace cannot be rendered, report that honestly, show the actual available projects in text as a fallback, and do not imply that a custom imitation is the plugin's interface.

## Workspace display contract

- The **project selector** is the first interface on fresh conversational entry.
- The **Graph** view is the existing exploratory project graph. Display it directly, with its linked nodes and media. Do not wrap it in another set of invented graph-management buttons or duplicate the navigation.
- Respect the project's existing selection and show project context through the connector, rather than inventing graph state.
- A service health response is not proof that any image has rendered. Verify actual media listing, delivery and display against a real asset before claiming image delivery works.

## Ownership and safety

These instructions guide the connected agent. They do not alter the sibling SDK UI itself. Maintain revision checks and run `verify_workspace` after graph/media mutations. Never initiate paid generation merely by opening a project.
