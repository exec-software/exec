# djinn-cdn

Files served read-only by the dashboard, through nil-web's rooted static
reader. Every symlink below this root is refused, including in intermediate
directories; a strong ETag is the SHA-256 of the exact bytes returned; the cap
is 2 MiB a file.

Keep this directory under the application's control. The reader does not
protect against a hard link placed inside it or a privileged mount change.
