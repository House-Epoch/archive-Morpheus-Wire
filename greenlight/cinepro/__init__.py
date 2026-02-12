"""
CineProAgent — Format-aware prompt engineering module.

Accepts a ConfirmedPackage (world config + script + references) and
generates format-specific StagedPromptPackages:
  - Comic:      pages → panels with image_prompt + dialogue
  - Video:      scenes → frames with 4 modalities (image/video/dialogue/sound)
  - Storyboard: flat frames with image_prompt + caption
"""
