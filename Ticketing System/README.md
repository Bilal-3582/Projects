# Security Request Portal

A lightweight locally hosted Python application for IT Support, InfoSec and Infra Security. No external cloud, package downloads, or database server are needed. Python 3.10+ is required.

## Quick start — Windows

1. Extract the ZIP into a folder on the designated server, e.g. C:\SecurityRequestPortal.
2. Install Python 3.10+ if not already installed, enabling the Python launcher/PATH during installation.
3. Double-click **setup.bat**. Enter a unique strong password (at least 12 characters) for each account. No default passwords are shipped.
4. Double-click **start-local.bat**, then open http://127.0.0.1:8080 on the server.

Accounts:

| Team | Username | Can do |
|---|---|---|
| IT Support | it_support | Submit tickets; view and export |
| InfoSec | infosec | Approve/reject tickets awaiting review; view and export |
| Infra Security | infra_security | Complete reviewed tickets after enabling/disabling access; view and export |

All three accounts may view all tickets. No account can modify another stage, edit an existing request, or delete tickets. Decisions and completion remarks are required. Each transition is enforced on the server and audited.

## Linux / command line

Open a terminal in the extracted folder.

    python3 app.py setup
    python3 app.py serve

On Windows replace python3 with py -3.

## Internal team access

Local HTTP is for single-machine testing only. For real deployment, use a dedicated internal host, a trusted certificate matching its internal DNS name, and restrict its firewall to authorized team subnets. Use HTTPS:

    py -3 app.py serve --host 0.0.0.0 --port 8443 --cert C:\certs\portal.crt --key C:\certs\portal.key

Linux uses python3 and Linux certificate paths. Open https://<internal-DNS-name>:8443 from team PCs. Use a PEM certificate (with required chain) and private key issued by your organization's internal CA. Do not use an untrusted certificate or expose the app to the public internet. To use the app with a reverse proxy, use a properly configured internal HTTPS backend or adapt its deployment with your security team's approval. The built-in HTTP server is suitable for a small pilot, not a hardened enterprise web server. Production rollout requires an internal security review, service/process supervision, access restrictions, and testing on your host.

## Workflow

1. IT Support fills out the security request form.
2. InfoSec receives the request in its work queue; it records a decision and mandatory remarks.
3. Approved requests are sent to Infra with the action **Enable access**. Rejected requests are sent to Infra with **Disable / deny access**. Infra performs/validates the action on the relevant system manually, records the implementation notes and confirms completion.
4. The status becomes **Completed**, while the approval/rejection and all history remain visible.

The portal is a record/workflow tool. It does not automatically configure FortiGate, AD, firewall rules, or other systems. It has no external integrations, email notification or SSO in this first version.

## Operations

- Database: data/portal.db (created during setup). Keep data on a local protected, persistent disk. Set PORTAL_DATA to a dedicated directory if needed.
- Backup: stop the portal, copy the entire data directory to encrypted/restricted backups, then restart. Test restores. Do not copy only the database while it is running.
- To reset a password: `py -3 app.py reset-password infosec` (choose the requested team username). Existing sessions are revoked.
- Eight failed logins within a ten-minute window from the same IP cause a temporary lockout. Successful authentication clears that IP's failures. Sessions expire after eight hours.
- Audit history is stored in the database, not cryptographically immutable; restrict file access. Shared team accounts identify the team rather than an individual. For individual accountability enable named users/SSO in a future production version.
- All displayed timestamps are UTC. Ticket IDs are generated automatically. Export CSV downloads the current records including decisions and implementation notes.
- Stop the app with Ctrl+C. For persistent hosting, configure a supervised service under a dedicated low-privilege user.
- To run automated workflow tests: `py -3 test_workflow.py` or `python3 test_workflow.py`; they use a temporary database, not production data.

## Dashboard Preview

![LoginScreen](screenshot_1.png)
![Dashboard](screenshot_2.png)
