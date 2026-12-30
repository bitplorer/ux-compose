- An action takes files: `@action(uploads=Uploads("files", max_bytes=5_000_000))`, with a parameter `files: list[UploadFile]`. The
  limits can come from an input of the component. The page and the server have the same rule. See "Files" in `docs/guides/FORMS.md`.
- **Breaking:** an action without `uploads=` takes no file, and `post_form` raises if it has a file input that its action does not take.
  With one that it takes, the files are sent also without `ux-channel.js`.
