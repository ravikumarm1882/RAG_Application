# Disposable DocGems lab for Windows

The storage suite covers interrupted transfers, scoped replicas with a fake OCI client, PostgreSQL jobs, cancellation and encrypted restore. Use [document operations](DOCUMENT_OPERATIONS.md) for the separate scheduling benchmark and staging checks.

Use Docker Desktop with the WSL 2 Linux engine and PowerShell 7.3 or newer. Start Docker Desktop first. From the repository root run

```powershell
pwsh -NoProfile -File .\DocGems-Lab.ps1 start
pwsh -NoProfile -File .\DocGems-Lab.ps1 status
pwsh -NoProfile -File .\DocGems-Lab.ps1 test
pwsh -NoProfile -File .\DocGems-Lab.ps1 stop
```

Start builds the current checkout and waits for the API and PostgreSQL. Building and pulling images require internet access. The test probes the development API inside its container, then runs disposable vector and account integration tests against Qdrant and PostgreSQL 17 using the same application image. The separate test containers share the PostgreSQL container's loopback interface. The API uses a separate loopback interface. This is a test harness without a browser endpoint or hosted OAuth.

The helper specifies the local desktop-linux context, Compose project docgems-lab and deploy/development.env for interpolation. It does not load the repository .env. Containers have no external network interface or published ports. Only migrations and required test files are mounted read-only. Data directories are tmpfs. Stopping containers discards their data. Use synthetic data only. The lab is independent of staging, production and the Windows application launcher.

The test command also checks monitoring and encryption, then creates a second temporary Qdrant server and a fresh database for the [restore rehearsal](OPERATIONS.md). It verifies permissions, session exclusion, file contents and workspace-scoped retrieval after recovery. PostgreSQL 17 client tools ship with the application image. Rebuild after source changes with the start command. No hosted credentials are needed.
The test command prints one PASS per stage and an overall PASSED summary. A failure identifies the stage, preserves diagnostics and returns a nonzero exit code. Expected cleanup warnings are checked by the tests.
