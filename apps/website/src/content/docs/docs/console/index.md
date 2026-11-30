---
title: The management console
description: Configure your community's COFY API from your browser, without writing code.
sidebar:
  label: Overview
  order: 0
---

The management console is where you set up and change your community's COFY API. Everything you change there is live within seconds; you never install or restart anything.

## Logging in

Open the console's address and log in with your account at your COFY host, such as your EnergyID account for the COFY that EnergyID hosts. Use the email address you were given access with.

If the console says you have no communities yet, nobody has given you access yet: ask whoever manages your community, or your COFY host, to [give you access](/docs/console/access/).

## Your communities

If you have access to several communities, the first page lists them, with how many modules each has and the status of its API. Click a community to open it. If you have access to just one, the console opens that one straight away.

At the top of a community's page you find:

- **Its API address**, with a button to copy it. Apps use this address to reach your community's data; see [connect an app](/docs/console/api-tokens/).
- **The status of its API**:

  | Status | What it means |
  | --- | --- |
  | Live | The API runs your latest saved settings. |
  | Changes pending | The API still runs the previous settings. Saved changes normally apply within a few seconds; if this stays, the new settings could not be applied: ask your COFY host. |
  | Unavailable | The API is not running. Ask your COFY host. |

The menu on the left leads to a community's pages, grouped under **Configuration** and **Permissions**. On a phone, the button at the top left opens it.

| Page | What you do there |
| --- | --- |
| [Integrations](/docs/console/integrations-and-sources/#integrations) | Connect the outside systems your community reads from, such as ENTSO-E, and check that they work |
| [Sources](/docs/console/integrations-and-sources/#sources) | Configure sources several modules share |
| [Community data](/docs/console/integrations-and-sources/#community-data) | Configure what the community keeps itself, like a tariff or where its members list comes from |
| [Modules](/docs/console/modules/) | Switch on the modules your community needs, and configure each one |
| [Secrets](/docs/console/integrations-and-sources/#secrets) | Store credentials, such as an API key, without showing them again |
| [API tokens](/docs/console/api-tokens/) | Create the keys other applications use to call your community's API |
| [Access](/docs/console/access/) | Decide who else can manage this community |

You only see the pages you are allowed to use.

## Your settings

The buttons at the top right switch between light and dark, and pick the console's language where it offers more than one. The person icon shows who you are logged in as, and leads to logging out. A system admin finds the administration at the foot of the menu.

## Where to start

1. Read the [concepts](/docs/concepts/), to know what modules, integrations, sources and resources are.
2. [Add an integration](/docs/console/integrations-and-sources/#integrations) for the outside system your data comes from.
3. [Add your first module](/docs/console/modules/#adding-a-module).
4. [Create an API token](/docs/console/api-tokens/) for the app that will use it.
