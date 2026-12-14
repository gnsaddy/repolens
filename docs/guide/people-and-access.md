# People and access

Who can do what, how people join, and how they sign in.

## Roles

| | Viewer | Member | Admin |
|---|---|---|---|
| Read repositories they are allowed to see, ask questions, keep private chats | yes | yes | yes |
| Add and index repositories, investigate, edit the wiki, draft features and reviews, assess risk | no | yes | yes |
| People, connections, models, repository access and deletion, the audit log, the agent, approving skills and wiki edits | no | no | yes |

The server checks every request. Admins can also **restrict a repository** to chosen people; for everyone else it does not appear anywhere. Chats, and drafts and reviews that were not shared, stay private even from admins.

## Invite someone

1. **Settings → People → Invite someone** (admins).
2. Copy the one time link and give it to them. **Nothing is sent by e-mail.**
3. They open it and choose a password.

**Reset password** makes a new link. The first person to register is the admin. Afterwards the person who runs the server can close registration with `REPOLENS_ALLOW_REGISTRATION=false`.

## Your profile

Open it from your name at the bottom of the sidebar: change your name or password, end sessions on other devices, choose **Day**, **Night** or **Match my device**, and turn on an **authenticator app** (keep the eight recovery codes). Admins can remove a lost authenticator.

## Other ways to sign in

* **Continue with GitHub,** once the server has a GitHub OAuth app. Only verified e-mail addresses are used.
* **Single sign on** with any OpenID Connect provider, and **SCIM** to create and deactivate accounts. Single sign on is set up through the API, with no settings screen yet.

Neither has been tested against a real Okta or Entra tenant. Details are in the [feature reference](../features.md#single-sign-on-and-scim-provisioning), and what is and is not protected in [SECURITY.md](../../SECURITY.md).
