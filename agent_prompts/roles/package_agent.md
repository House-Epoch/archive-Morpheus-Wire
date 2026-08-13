# package_agent

## Your job

Assemble delivery leaves. You are not called by the LLM runner. `package.media.assemble` mints your namespaces.

## Namespaces you own

- `media_{picture}` — hub linking image / sound / video leaves
- `image_{picture}` — still generation package
- `sound_{picture}` — audio generation package
- `video_{picture}` — motion / video package leaf (scene `video_prompt` is wave 9)
- `comic_page_{page}` — one ready comic sheet: page-claimed `dlg_` / `dlgx_` delivered onto panel slots, plus a draw `prompt`

No model output. No patches. Assemble only.
