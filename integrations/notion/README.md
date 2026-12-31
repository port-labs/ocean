# Notion

An Ocean integration that brings Notion into Port: users, databases and their data sources (with the property schema), pages and database rows (with their status and every property), and open comments.

See [KNOWLEDGE.md](KNOWLEDGE.md) for the API facts behind it and [CONTRIBUTING.md](CONTRIBUTING.md) for local development.

## Setup

1. **Create a connection.**
   - Create an internal connection at https://www.notion.so/profile/integrations.
   - Turn on the **Read content** capability. Add **Read comments** for comments, and **Read user information including email addresses** for users.
   - Copy its secret into `notionToken`.
2. **Share content with the connection.** Notion only shows a connection what's shared with it. On each top-level page or database, choose **••• → Connections** and add it. Children are included.
## Kinds

| Kind | Default blueprint | Selector |
|---|---|---|
| `user` | `notionUser` | |
| `database` | `notionDatabase` | |
| `data-source` | `notionDataSource` (property names, schema, status options) | |
| `page` | `notionPage` (status, all properties, parent data source or page) | `dataSourceIds`: only pages of these data sources |
| `comment` | `notionComment` | `dataSourceIds`: only comments on these data sources' pages. One API call per page. |

Incremental resyncs (when turned on for the installation) refresh `page` and `data-source` entities edited since the last run, sorting Search by `last_edited_time` or filtering the selected data sources by it. They only upsert: deletions arrive with the next full resync. The other kinds sync on full resyncs.

To sync one database's rows with their status, put its data source ID in the `page` selector:

```yaml
- kind: page
  selector:
    query: 'true'
    dataSourceIds: ["248104cd-477e-80af-bc30-000bd28de8f9"]
```

## Example: gate work on PRD approval

A Notion database of PRDs with a **Status** property (`Draft`, `In review`, `Approved`) becomes a `notionPrd` blueprint that automations and workflows can wait on.

Blueprint:

```json
{
  "identifier": "notionPrd",
  "title": "Notion PRD",
  "icon": "Notion",
  "schema": {
    "properties": {
      "status": {"type": "string", "title": "Status", "enum": ["Draft", "In review", "Approved"],
                 "enumColors": {"Draft": "lightGray", "In review": "yellow", "Approved": "green"}},
      "url": {"type": "string", "format": "url", "title": "URL"},
      "owners": {"type": "array", "title": "Owners", "items": {"type": "string", "format": "user"}},
      "factoryRun": {"type": "string", "format": "url", "title": "Factory run"},
      "lastEditedTime": {"type": "string", "format": "date-time", "title": "Last edited"}
    }
  },
  "relations": {
    "page": {"target": "notionPage", "required": false, "many": false},
    "lastEditedBy": {"target": "notionUser", "required": false, "many": false}
  }
}
```

Mapping, next to the default `page` resource:

```yaml
- kind: page
  selector:
    query: 'true'
    dataSourceIds: ["<the PRD database's data source ID>"]
  port:
    entity:
      mappings:
        identifier: .id
        title: '[.properties[] | select(.type == "title") | .title[]?.plain_text] | join("")'
        blueprint: '"notionPrd"'
        properties:
          status: .properties.Status.status.name
          url: .url
          owners: '[.properties.Owner.people[]?.person.email | select(. != null)]'
          factoryRun: '.properties["Factory run"].url'
          lastEditedTime: .last_edited_time
        relations:
          page: .id
          lastEditedBy: .last_edited_by.id
```

Reviewer comments sync as `notionComment` entities related to the page. To include inline comments on text and blocks, set `includeInlineComments: true` on the `comment` resource. The resync then reads every block of the selected pages, one API call per block. That uses much more of Notion's rate limit and makes the resync take longer, so keep `dataSourceIds` set.

The API stops listing a comment once it is **resolved**, so it leaves Port at the next resync. To gate on "no open comments", list the page's comments from Notion when you make the decision (`GET /v1/comments?block_id=<page id>` returns open comments only).
