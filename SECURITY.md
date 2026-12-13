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

## Local document processing

Use local conversion only with files you trust. MarkItDown runs inside the
API process. LibreOffice, when present, runs with a temporary profile.
Neither provides a security sandbox.

Local TeX runs outside the API in a fresh temporary directory. The API checks
the SHA-256 digest of the official Tectonic 0.16.9 archive on every use. The
worker starts with an explicit environment containing no provider keys,
validates archive paths and sizes, and runs Tectonic with `--untrusted`.
It limits CPU time to 30 seconds, file size to 64 MiB and wall time to
180 seconds after download. Linux limits address space to 768 MiB. On macOS
the API samples resident memory every 250 ms and stops the worker above
768 MiB. Sampling can miss short spikes.

The worker still has the local account's filesystem permissions and network
access for TeX resources. The archive digest covers the executable download
only. For stronger isolation, use the Compose compiler with its preloaded
bundle and enable the authoring profile for Office documents. Keep these
services on private networks.
