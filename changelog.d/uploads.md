### Added

- An action takes files: `@action(uploads=Uploads("files", max_bytes=5_000_000))`, with a parameter `files: list[UploadFile]`. The
  limits can come from an input of the component. The page and the server have the same rule. Guide: `docs/guides/FORMS.md`, "Files".
- `post_form` with a file input sends the files also without `ux-channel.js`. If its action does not take them, painting it raises.
