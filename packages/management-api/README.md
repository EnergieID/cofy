# COFY Management API

COFY Management API provides endpoints to manage one or more COFY configurations.

It depends on cofy-api and uses its module settings models for polymorphic module configuration.

This is the backend for route 2 in the [root README](../../README.md), hosting more than one
community behind a single management layer. It's a plain CRUD/config API with no UI of its own -
pair it with [packages/frontend-sdk](../frontend-sdk) and
[packages/web-components](../web-components) (or the default console,
[apps/management-web](../../apps/management-web)) for a UI, or drive it directly if you're
building your own tooling. [apps/demo_multitenant](../../apps/demo_multitenant) shows the whole
stack running together.

## Configuration

`COFY_MANAGEMENT_DATA_DIR` and `COFY_MANAGEMENT_COMMUNITIES_DIR` must be set to writable
directories - there is no built-in default. The first holds who may do what in
`access/users.yaml`, and which types communities may configure in `access/allowed.yaml`; the second the community
configs, as `<slug>.yaml`. They are apart so the
community configs can live elsewhere: the [runner](../runner) serving them needs nothing else. See [apps/demo_multitenant](../../apps/demo_multitenant)
for a worked example, including a reset script that restores its data to committed defaults.

Every write replaces a file whole, renaming a new one over it, so whatever reads the files without
going through this API never sees one half-written; the locks writes take are on hidden `.lock`
files beside them. A community config's `revision` is raised by one on every write; raise it when
editing one by hand too, so the change shows as a new revision.

`COFY_MANAGEMENT_COMMUNITIES_URL` must be set to where the communities' APIs are served, such as
`https://cofy.example/communities` - by the [runner](../runner), or anything else serving each
under its slug. A community's `api_url` is its slug under it, and
`/management/communities/{slug}/status` asks its `/health` for the revision it runs, answering in
one of three states: `live` when that is the saved one, `pending` while it is an earlier one - for
a few seconds after a change, or for as long as the change fails to apply - and `unavailable`. Why
is in the log of what serves it, not in the answer.

`COFY_MANAGEMENT_SECRETS_ENCRYPTION_KEY` must be set to the public key of a key pair made with `task keypair`, which
prints it and the runner's private key as the lines to put in a `.env`. Every secret written through this API is stored encrypted with it, so only what holds the private key - the
[runner](../runner), and this API when given it below - can read it. The API won't start without it.

`COFY_MANAGEMENT_SECRETS_DECRYPTION_KEY`, optional, is that private key, which
`/management/communities/{slug}/integrations/{name}/status` decrypts an integration's secrets with to check whether its
outside system accepts them. Without it, an integration with an encrypted secret can't be checked. The status is
`connected`, `unchecked` when the integration has nothing to check, or `failing` with why.

## Logging in

Every route needs a login, except the login itself. The API doesn't keep accounts: it logs people
in through an OpenID Connect provider of your choice - Keycloak, Authentik, Entra ID, Duende
IdentityServer, ... - as a confidential client using the authorization code flow with PKCE, and
keeps who logged in in a signed, HTTP-only session cookie. The browser never holds a token.

| Variable                             | Meaning                                                       |
|--------------------------------------|---------------------------------------------------------------|
| `COFY_MANAGEMENT_OIDC_ISSUER`        | The provider's issuer URL, where its discovery document is.   |
| `COFY_MANAGEMENT_OIDC_CLIENT_ID`     | This API's client id at the provider.                         |
| `COFY_MANAGEMENT_OIDC_CLIENT_SECRET` | Its client secret.                                            |
| `COFY_MANAGEMENT_OIDC_SCOPES`        | Optional, `openid profile email` by default.                  |
| `COFY_MANAGEMENT_SESSION_SECRET`     | A long random value the session cookie is signed with.        |
| `COFY_MANAGEMENT_SESSION_LIFETIME`   | Optional, how long a login lasts, as an ISO 8601 duration; `PT8H` by default. |
| `COFY_MANAGEMENT_SECURE_COOKIES`     | Optional, `true` by default; `false` only to develop over plain HTTP. |

The API won't start without the first four. At the provider, register the redirect URI
`https://<host>/auth/callback`, and have it report a verified `email` claim, in the ID token or
from its userinfo endpoint.

Behind a TLS-terminating proxy, run uvicorn with `--proxy-headers` so that callback URL is built
with the public scheme and host.

### Logged in by another app

An app embedding the console (see [apps/management-web](../../apps/management-web#embedding-the-console)) that logs
its users in at the same provider hands the console its own access token, which the console sends as
`Authorization: Bearer`. Then the console is whoever is logged in to that app, without a login or a session here.

| Variable                         | Meaning                                                                          |
|----------------------------------|----------------------------------------------------------------------------------|
| `COFY_MANAGEMENT_HOST_CLIENTS`   | The client ids of such apps at the provider, comma-separated; none by default.    |
| `COFY_MANAGEMENT_HOST_ISSUERS`   | More providers whose tokens for those apps are taken, comma-separated; optional.  |
| `COFY_MANAGEMENT_CORS_ORIGINS`   | The sites their pages are on, such as `https://app.example`, comma-separated.      |

Only the clients listed are taken, by the `client_id` of their tokens - not their audience, which is the app's own
APIs. Such a token, a JWT from this issuer, goes to the provider's userinfo endpoint, once per token: the provider
only answers for a token it issued that still holds, and the answer says whose it is, with their email. So the app's
client has to ask for the `email` scope, or nothing granted by email is theirs. A token that doesn't hold is refused,
even beside a session cookie, so the app knows to renew it.

`COFY_MANAGEMENT_HOST_ISSUERS` is for providers that share this provider's users, such as a staging copy of it on the
same user database, so an app's staging site can embed this console. Their tokens go to their own userinfo endpoint,
but their people are recorded as this provider's: a subject there is taken to be the same person here. So only list a
provider that shares the users, and that you trust as much as this one - whoever can get a token from it can act as
anyone here.

The sites listed may call the API and load the console's files from their pages. They never get the cookies: an
app on another site always brings its token.

### Community tokens

The console also reaches a community's own API, served under its slug by the
[runner](../runner). For that, whoever is logged in here - by session or by a host's token - asks
this API for a short-lived token for one community they have a role in:
`POST /management/communities/{slug}/token`. The community's API accepts it beside its own API keys,
acting as the person it names, with the role their grant gives them there. It stops working when its
short lifetime is up - ask for a new one - so revoking a grant takes at most that long to bite, and
the community's API never needs this API to be reachable to check a token.

| Variable                            | Meaning                                                                        |
|-------------------------------------|--------------------------------------------------------------------------------|
| `COFY_MANAGEMENT_COMMUNITY_TOKENS_KEY` | The key tokens are signed with, hexadecimal, at least 32 bytes; make one with `openssl rand -hex 32`. Shared with the runner, which checks it; without it, no tokens are issued. |
| `COFY_MANAGEMENT_COMMUNITY_TOKENS_TTL` | Optional, how long an issued token works, as an ISO 8601 duration; `PT5M` by default. |

The key never enters community settings: it reaches both sides through their environment. Give the
runner the same value as `COFY_RUNNER_COMMUNITY_TOKEN_KEY`.

### Who may do what

Everyone who may do something is listed in `access/users.yaml` in the data directory, each with
the role they have in each community:

```yaml
users:
  - email: you@example.com
    system_admin: true
  - email: ann@example.com
    grants:
      demo: community_admin
```

- **System admins** may do everything. Who they are is edited in this file on the server, not
  through the API.
- **Community admins** may manage the communities they are granted, including who else has
  access to them, through `/management/communities/{slug}/grants`. Deleting a community takes
  away every role in it.
- **Community editors** may manage the modules, resources and integrations of the communities they
  are granted. Their tokens and who has access are
  out of their reach.
- **Operators** may see the communities they are granted, and nothing else; the dispatch work will
  grow their overrides into this role.
- **Installers** may manage the assets of the communities they are granted - the devices they install
  and service - and read those communities' integrations, which the asset forms' pickers read.

- **Clients** are programs, such as an app that creates communities for its users. See [Clients](#clients).

Access is granted to an email, since that is all anyone knows of a person who hasn't logged in yet.
At that person's first login with a verified email, their identity at the provider is written
in beside it and matched on from then on, so changing their email there neither loses their
access nor hands it to whoever gets the address next. Logging in with a changed, verified email updates it here, and
brings along anything granted to the new address meanwhile - unless another account has that address.

A permission is an action - `read` or `write` - on a subject of a community: its own settings,
its modules, resources, integrations, grants, or the types it may use (`cofy/management/auth/access.py`). A role is a
set of permissions, so adding one - a viewer, say - is a matter of listing what it may do.

Every route is registered with the rule of `cofy/management/policies/` guarding it, and a router
refuses a route without one. One policy covers every subject alike: seeing it takes `read` on it,
changing it `write`. A subject whose rules differ gets a subclass, as communities do, which only
a system admin may delete. System admins are let through every rule.

`/auth/me` reports what the person logged in may do, per community, and outside any one community
(`slug: null`), such as creating communities, for a system admin or with a global role. Listing communities takes
being able to see at least one; anyone else is refused, as for a community they can't see.

### Clients

A program calls the API with an API key, as `Authorization: Bearer <key>`, instead of logging in. Clients are listed
in `access/users.yaml` beside the people, by a system admin, with the hash of their key:

```yaml
clients:
  - name: energyid
    hash: sha256:...
    roles: [community_creator]
```

Make a key and its hash with
`uv run python -c "from cofy.api import generate_key, hash_key; k = generate_key(); print(k, hash_key(k))"`, list the
hash, and give the key to whoever runs the client; it is not stored.

Besides the roles they are granted in a community, people and clients alike may have **global roles**, outside any
one community, in `roles`. A **community creator** may create communities, and gets a role in each one it creates: a
person becomes its community admin, and a client gets the **integration** role, to look after it for whoever it
created it for: it may see that community, manage its API tokens, and manage who has access to it - but only through
the grants it manages, never its configuration. A system admin can give a client that role in an existing community
by adding it to the client's `grants`.

A client manages grants as a whole: `PUT /management/communities/{slug}/managed-grants` with every grant it wants
there replaces the grants it manages, granting, changing and revoking to match, and leaves every other grant be. Like
any grant, a managed one is to an email, and goes to whoever logs in with it. Someone with a grant there the client
doesn't manage is left as they are and reported back as `skipped`. People see a managed grant in the console, but can't change or revoke it: only its client does.

### Which types communities may configure

System admins restrict which types each community may use. A type belongs to a group: a module type (`module`), a
kind of resource holding one type of value (`resource`, such as `tariff`), or a member of the family a kind of
resource holds (named after that kind: `integration`, such as `entsoe`, `source`, such as `entsoe_day_ahead`, or
`member_source`, such as `demo_members`). Each type is available by default or
not, and its exceptions are the communities for which the opposite holds; a type that isn't listed is available
everywhere. They are kept in `access/allowed.yaml` in the data directory, apart from the community configs, as they
are not the community's to change:

```yaml
module:
  directive:
    default: false
    exceptions: [demo]
source:
  entsoe_day_ahead:
    default: true
    exceptions: [acme]
```

- `/management/allowed-types` lists every type with its availability, and a `PUT` of
  `/management/allowed-types/{group}/{type}` replaces one.
- `/management/communities/{slug}/allowed-types` lists every type with whether that community may use it, and a
  `PUT` of `.../allowed-types/{group}/{type}` with `{"allowed": ...}` allows one to it or not, keeping its default:
  the community becomes an exception to it, or no longer is one.
- `/management/communities/{slug}/catalog/modules` and `.../catalog/resources` list the module types and resource
  kinds a community may configure, to whoever may see its modules or resources. In their JSON Schemas, a type it may
  not use is one nothing is valid against (`{"not": {}}`), wherever it is nested; the console offers no such branch of
  a union, and explains a field nothing fits. A resource kind is listed while one of the types it holds may be used.
- A type a community may not use can't be given anywhere: not as a module, not in a resource, and not inline in a
  module or resource either. What it already has keeps running, but can only be deleted - or, for a resource, still
  be referenced.

Deleting a community drops it from every type's exceptions.

### EnergyID

EnergyID's identity server is a Duende IdentityServer, configured in its database. The
management API needs a client there with:

- a client secret, the `authorization_code` grant, PKCE required and consent off;
- the redirect URI `https://<host>/auth/callback`, and `https://<host>/` as post-logout redirect URI;
- the scopes `openid`, `profile` and `email`, with the `email` identity resource present.

Each such client counts towards the clients the Duende license allows. EnergyID's own web app needs none: it embeds
the console with its own tokens, as `EnergyID-WebApp` in `COFY_MANAGEMENT_HOST_CLIENTS` - see
[Logged in by another app](#logged-in-by-another-app). Its tokens have to be JWTs, not reference tokens, and it has
to ask for the `email` scope.

For development, `task dev-idp` runs a local provider built on Duende as well - see
[apps/demo_multitenant](../../apps/demo_multitenant).

## Development

```sh
uv sync --group dev
poe run
```

Common commands:

```sh
poe test
poe lint
poe format
poe check
```
