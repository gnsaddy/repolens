# Graph

See how your repositories depend on each other, with the proof for every link.

* **Where:** **Graph** in the sidebar.
* **Who:** everyone looks. Members save systems and write overviews.
* **Language model:** only for questions and written overviews.

## Use it

1. Pick two or more repositories.
2. Read the picture. Each repository has its own area. A dashed amber line is a link from one repository into another.
3. Click a node or a line to see the file, line and proof.
4. **Save as a system** to keep the selection and share it with the workspace.

## What counts as a link

Imports of a package another repository provides, calls to a URL another repository serves, declared dependencies in manifests, and names one repository defines and another uses (images, services, queues, topics, tables and repository addresses). Matches by name alone are **hidden unless you ask**, because most are coincidences.

## Questions it answers

| Question | Where |
|---|---|
| What breaks if I change this? | Click a class, function or file, then read **Blast radius** |
| What do others use from this repository? | **Public surface** |
| What is new or gone this week? | **What changed** |
| Which repositories change together, and where does trouble gather? | **Repositories that change together** and the heat map |
| Are we breaking our own rules? | In a saved system, add a rule such as "orders must not depend on admin". Loops between repositories are listed too |
| Anything else about these repositories | **Ask about these repositories**. It uses only the repositories you picked |

**Create knowledge for these repositories** writes a shared overview from the facts on the page. The picture can be downloaded as SVG, PNG, Mermaid or JSON.

## Limits

* Links through a shared database or a value set at run time are not seen. The page lists languages it could not read, so an empty picture is not mistaken for "no dependencies".
* A repository you cannot open is counted but never named.
* After adding support for a file type, **Reindex** the repository.
* Up to 15 repositories in a system.
