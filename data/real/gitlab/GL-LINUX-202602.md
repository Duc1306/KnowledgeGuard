---
id: GL-LINUX-202602
version: 49916f2f6b
title: "Linux Desktop OS"
owner: GitLab
status: published
effective_from: 2026-02-05
effective_to:
supersedes:
effective_from_basis: ngày commit, văn bản không ghi ngày hiệu lực
source_url: https://gitlab.com/gitlab-com/content-sites/handbook/-/blob/49916f2f6b4ed3406fe12268fa8a5e14434ce66e/content/handbook/security/corporate/systems/linux/_index.md
source_commit: 49916f2f6b4ed3406fe12268fa8a5e14434ce66e
licence: MIT, xem NOTICE.md
---

# Linux Desktop OS

## Requirements

All Linux endpoints must meet the following security and compliance standards:

| Requirement | Details |
| :--- | :--- |
| **Fleet Enrollment** | Mandatory for all Linux endpoints. [Enrollment instructions](https://internal.gitlab.com/handbook/security/corporate/tooling/fleet/#enrolling-in-fleet) (internal link) |
| **EDR Agent** | CrowdStrike or SentinelOne (region-dependent, installed automatically via Fleet) |
| **Full-Disk Encryption** | LUKS encryption required |
| **Firewall** | Must be enabled (`ufw`) |
| **OS Version** | Ubuntu LTS (Latest) |
| **Security Patches** | Must be applied within 7 days of release |
| **User Account** | Must be a regular user account; use `sudo` for administrative actions |
| **YubiKey** | YubiKey 5 FIPS required for authentication |

For YubiKey setup, see the [ordering guide](/handbook/security/corporate/systems/yubikey/purchasing/) and [user guide](/handbook/security/corporate/systems/yubikey/2fa/).

## EDR Requirements by Region

EDR deployment is required on all team member endpoint systems, including virtual machines. Docker containers are excluded from MDM/EDR enrollment requirements.

| EDR Solution | Regions |
| :--- | :--- |
| **SentinelOne** | Netherlands, Germany, Italy, Austria |
| **CrowdStrike** | All other regions |

**Note:** Virtual hosts on laptops must also have the EDR agent installed.

## Fleet Enrollment

Fleet is our osquery-based device management and visibility platform for Linux endpoints. It is used to:

- Confirm security settings
- Verify encryption and firewall status
- Deploy the EDR solution
- Enable remote wipe capability
- Provide real-time queries of device state
- Software inventory and vulnerability detection

All Linux endpoints must be enrolled in Fleet. Visit the [Fleet handbook page](https://internal.gitlab.com/handbook/security/corporate/tooling/fleet/) for enrollment instructions.
