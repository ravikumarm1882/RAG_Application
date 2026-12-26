# Oracle A1 retry utility

Standalone PowerShell 7.3+ utility. No DocGems dependencies, .env changes, background tasks or saved credentials. Keep the terminal open and the machine awake. Ctrl+C stops the loop.

## Before running

1. Install the [OCI CLI](https://docs.oracle.com/en-us/iaas/Content/API/SDKDocs/cliinstall.htm). Verify with `oci --version`. Configure a dedicated API signing profile with `oci setup config` and register its public API key in OCI. The API signing key is separate from your instance SSH key. Keep both private keys outside this repository. Use a standard CLI configuration without custom parameter defaults, output filters or endpoint overrides.
2. In Hyderabad check for resources left by failed attempts. Reuse the public **docgems-staging-subnet** or **public subnet-docgems-staging-vcn** in the root compartment, or create it first if the console did not save it. Verify the internet gateway, routing and SSH ingress restricted to your IP. Copy its subnet OCID and your tenancy OCID. The utility does not create networks or assign public IPs.
3. Confirm Always Free eligibility, remaining compute hours, memory hours and storage across **all compartments** in OCI. The script cannot guarantee zero cost. It requests one VM.Standard.A1.Flex, 2 OCPUs, 12 GB memory, Ubuntu 24.04 Minimal ARM64, 50 GB boot disk with in-transit encryption, no additional volumes. Confirm you have the matching SSH private key.
4. Use one machine and one operator. Do not launch manually while the script runs. Local locking and root-compartment instance checks cannot prevent concurrent launches from other machines.

## From the repository root in PowerShell 7.3+

Run a read-only preflight first.

```powershell
pwsh -NoProfile -File .\tools\oracle-retry\Retry-Oracle.ps1
```

The utility reads the DEFAULT profile in ~/.oci/config, uses ~/.ssh/docgems-staging.key.pub and discovers one available public staging subnet in the root compartment. It verifies the staging VCN name and public CIDR 10.0.0.0/24. Use -Profile, -PublicKey or -Subnet for explicit selections. If supplied, -Tenancy must match the profile.

Enter the encrypted API signing key passphrase once per run at the masked prompt. PowerShell retains a SecureString during the run and passes plaintext through each OCI child process environment. It does not put the passphrase in command arguments, the parent environment, files or logs. Run only on a trusted machine. Privileged process inspection may reveal it.

After confirming the allowances and reviewing the plan, opt in to **real launches** with

```powershell
pwsh -NoProfile -File .\tools\oracle-retry\Retry-Oracle.ps1 -Launch -ConfirmedFreeAllowance
```

Defaults are 12 attempts spaced 30 minutes apart. Override with -MaxAttempts and -IntervalMinutes.

The launch request itself tests capacity. Only an explicit out-of-capacity message triggers a retry. The first attempt is immediate. A successful API response ends the loop before the VM reaches Running. Inspect the instance in OCI, then configure public access and follow [Oracle staging](../../ORACLE_STAGING.md).

Logs and locks are under `$HOME/.oci/docgems-retry`. If launch.pending remains after an interruption or error, check the console and audit events for a delayed successful launch. Only after confirming no launch is pending or succeeded, rename that marker manually to allow a new attempt. A stale run.lock filename is harmless. Authentication, quota and unexpected CLI errors stop the run. Run `pwsh -NoProfile -File tools/oracle-retry/Test-Retry.ps1` for offline tests.
