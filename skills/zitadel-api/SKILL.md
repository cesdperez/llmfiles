---
name: zitadel-api
description: Zitadel IAM API for orgs, projects, users, roles, service accounts, and instance settings. Use whenever a request, script, or config calls the Zitadel API or changes Zitadel state.
---

# Zitadel API

Internal management only. Use v2 APIs, except where an example below calls `management/v1` or `admin/v1`. Auth via PAT for scripts, Private Key JWT for services.

## Auth

All requests need a Bearer token. For management APIs the token **must** include:
```
urn:zitadel:iam:org:project:id:zitadel:aud
```

**PAT (simplest):** put it in `TOKEN` and call the API through this helper. The token reaches curl on stdin, so it never shows in the process list. Define the helper in the same Bash call that uses it.

```bash
zapi() { printf 'header = "Authorization: Bearer %s"\n' "$TOKEN" | curl -sS -K - -H "Content-Type: application/json" "$@"; }
```

**Client Credentials:**
```bash
printf 'user = "%s:%s"\n' "$CLIENT_ID" "$CLIENT_SECRET" | curl -sS -K - -X POST "$DOMAIN/oauth/v2/token" \
  -d "grant_type=client_credentials&scope=openid+urn:zitadel:iam:org:project:id:zitadel:aud"
```

## Hierarchy

```
Instance (root)
└── Organizations
    ├── Users (humans + machine accounts)
    └── Projects
        ├── Roles
        └── Authorizations (user ↔ role)
```

## Users

```bash
# Create human user
zapi -X POST "$DOMAIN/v2/users/new" \
  -d '{"organizationId": "'"$ORG_ID"'", "human": {"profile": {"givenName": "Jane", "familyName": "Doe"}, "email": {"email": "jane@example.com", "isVerified": true}}}'

# Create machine/service account
zapi -X POST "$DOMAIN/v2/users/new" \
  -d '{"organizationId": "'"$ORG_ID"'", "machine": {"name": "my-service", "description": "Backend service"}}'

# Search users
zapi -X POST "$DOMAIN/v2/users" \
  -d '{"query": {"limit": 100}, "queries": [{"userNameQuery": {"userName": "jane", "method": "TEXT_QUERY_METHOD_STARTS_WITH"}}]}'

# Get user by ID
zapi "$DOMAIN/v2/users/$USER_ID"

# Delete user
zapi -X DELETE "$DOMAIN/v2/users/$USER_ID"
```

## Organizations

```bash
# List orgs
zapi -X POST "$DOMAIN/v2/organizations/_search" -d '{"query": {"limit": 100}}'

# Create org
zapi -X POST "$DOMAIN/v2/organizations" -d '{"name": "My Org"}'

# Get org
zapi "$DOMAIN/admin/v1/orgs/$ORG_ID"
```

## Projects

```bash
# Create project (scoped to org via header)
zapi -X POST "$DOMAIN/management/v1/projects" \
  -H "x-zitadel-orgid: $ORG_ID" \
  -d '{"name": "My Project"}'

# Add role to project
zapi -X POST "$DOMAIN/management/v1/projects/$PROJECT_ID/roles" \
  -H "x-zitadel-orgid: $ORG_ID" \
  -d '{"roleKey": "admin", "displayName": "Admin"}'

# Assign role to user. This v2 service has no REST path, so call the method by its full name
zapi -X POST "$DOMAIN/zitadel.authorization.v2.AuthorizationService/CreateAuthorization" \
  -d '{"userId": "'"$USER_ID"'", "projectId": "'"$PROJECT_ID"'", "organizationId": "'"$ORG_ID"'", "roleKeys": ["admin"]}'
```

## Instance / Root Config

```bash
# Get instance settings
zapi "$DOMAIN/v2/settings"

# Set default org
zapi -X PUT "$DOMAIN/admin/v1/orgs/default/$ORG_ID"

# List instance admins
zapi -X POST "$DOMAIN/admin/v1/members/_search" -d '{}'

# Add instance admin
zapi -X POST "$DOMAIN/admin/v1/members" \
  -d '{"userId": "'"$USER_ID"'", "roles": ["IAM_OWNER"]}'
```

## Pitfalls

- **Missing audience scope** → silent 401 "invalid audience". Always add `urn:zitadel:iam:org:project:id:zitadel:aud`.
- **Wrong org context** → use `x-zitadel-orgid` header for management v1 calls scoped to an org.
- **Role assignment silently succeeds in wrong scope** → double-check `orgId` + `projectId` combo.
- **PATs shown only once** → copy immediately on creation.
