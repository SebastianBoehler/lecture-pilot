# Security

Run LecturePilot on a trusted, single-user machine. Report suspected problems
privately to the repository owner. Keep credentials, course material and
learner records out of public issues.

The local app has no authentication. The API checks the peer address, Host
and exact Origin for writes. These checks do not prevent another local
process from impersonating the learner, deleting files or spending provider
credits. Do not expose the app through a tunnel, public proxy or shared host.

The workspace contains plaintext material and personal data. Protect it and
its backups with local filesystem permissions. Keep provider keys in
`.env.local`. Your provider receives the content included in model requests.
Use material you are permitted to share with that provider.

The API limits upload size, checks supported paths, signatures and media
types, and stages files before indexing. These checks do not scan for malware.
The Compose stack gives the document converter and LaTeX compiler separate
internal networks, temporary storage and resource limits. Neither service
receives provider keys or a workspace mount.
