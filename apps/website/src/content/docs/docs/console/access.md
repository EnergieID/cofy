---
title: Give others access
description: Let others manage your community in the console.
sidebar:
  order: 4
---

The Access page lists who may manage this community. You see it if you are a community admin.

## Giving someone access

1. On the Access page, click **Grant access**.
2. Enter the **email** address the person logs in with.
3. Choose their **role**.
4. Click **Grant**.

They can log in right away. Until they do, their status is **Awaiting first login**; at their first login, access is tied to their account, and their status becomes **Account linked**. From then on, it stays theirs even if they change the email address of their account.

The person needs an account at your COFY host, with a verified email address.

## Roles

| Role | May |
| --- | --- |
| Community admin | Everything in this community: its modules, integrations, resources, API tokens, and who else has access. Not the community itself or which types it may use — ask a system admin for those. |
| Community editor | Seeing the community and changing what is configured in it: its modules, integrations and resources. No API tokens, and no say over who has access. |

## Taking access away

Click **Revoke** beside the person. From then on they can no longer see or change the community.

## Access managed elsewhere

When an app looks after your community for you, such as EnergyID, it may manage some of the access itself. Those
people are marked **Managed by** that app, and have no **Revoke**: change their access in the app instead.
