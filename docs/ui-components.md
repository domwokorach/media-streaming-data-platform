# UI components

Reusable components live in [`dashboard/components/`](../dashboard/components/). Pages in [`dashboard/views/`](../dashboard/views/) compose them, and no page re-implements a component. The **Component Gallery** page renders most of them with example data.

Rules for all components:

- Icons come from the registry (`icon("name")`), never from literal shortcodes or emoji.
- Status is shown with an icon and text, never colour alone.
- Numbers are `Measurement` objects that state their kind (measured, proposed target, estimate, not available) and their source.
- A component takes data and renders it. It does not read files, databases or the network itself; adapters and the service layer do that.
- Pure logic (filtering, pagination, manifest building, formatting) is a plain function, so it can be tested without Streamlit.

## Reference

| Module | Public API | Purpose |
| --- | --- | --- |
| `icons.py` | `icon(name)`, `icon_html(...)`, `REGISTRY`, `google_fonts_stylesheet()` | Central Material Symbols registry ([material-symbols.md](material-symbols.md)) |
| `branding.py` | `APP_NAME`, `brand_mark()`, `resolve_logo()` | Logo path and Material Symbol fallback (no Streamlit import) |
| `sidebar.py` | `render_logo()`, `render_context(...)`, `render_notifications(...)`, `render_analytics_controls(...)` | Native `st.logo`, environment selector, identity, notification centre, Analytics page controls |
| `header.py` | `render_header()`, `page_header(...)`, `breadcrumb(...)` | Branded Overview header; standard header with breadcrumb, icon, data-source badge and description |
| `metric_cards.py` | `metric_card(m)`, `metric_row(ms, icons)` | Bordered metric with a kind badge; rows of at most four that stack on narrow screens |
| `status_indicators.py` | `status_badge(s)`, `kind_badge(m)`, `health_badge(ok)`, `status_text(s)`, `STATUS`, `KIND` | Accessible labels for the 11-state lifecycle and measurement kinds |
| `product_cards.py` | `product_card(...)`, `product_detail(...)` | Catalogue cards; detail panel with Overview, Operations, Configuration and Resources tabs |
| `provisioning_form.py` | `FormValues`, `build_document(values)`, `render_form(policy, ...)`, `load_into_session(values)` | Self-service form. Required controls shown as always on, unsupported capabilities shown as unavailable. |
| `validation_messages.py` | `render_issues(issues)`, `issues_markdown(issues)` | Errors, then warnings, each with a fix |
| `config_preview.py` | `yaml_preview(text, file_name=, key=)` | YAML with a copy button (from `st.code`) and a download button |
| `data_tables.py` | `data_table(frame, key=, ...)`, `filter_frame`, `sort_frame`, `paginate` | Search, multi-value filters, sorting and pagination |
| `monitoring_charts.py` | `time_series(...)`, `breakdown(...)` | Theme-coloured charts that always state their source |
| `deployment_logs.py` | `deployments_frame(ds)`, `log_viewer(text)` | Deployment history table; log view that sanitises again on display |
| `confirmation_dialogs.py` | `Confirmation`, `open_confirmation(c, on_confirm, on_done)` | Modal showing environment, resources, impact and required authorisation. Destructive actions need typed confirmation, which the service re-checks. |
| `states.py` | `empty_state`, `error_state`, `not_configured`, `loading`, `mode_banner` | Consistent empty, error, not-configured, loading and demo-mode states |

Tooltips use each widget's `help=` argument. Loading indicators use `st.spinner` through `states.loading`, or a cache's `show_spinner`.

## Example

```python
from dashboard.adapters import Measurement, unavailable
from dashboard.components.icons import icon
from dashboard.components.metric_cards import metric_row
from dashboard.components.status_indicators import status_badge
from catalog.provisioning import Status

metric_row([Measurement("Events processed", 300, source="local store", synthetic=True),
            unavailable("Pub/Sub backlog", "Cloud Monitoring is not configured.")],
           icons=[icon("done_all"), icon("hub")])
status_badge(Status.PENDING_APPROVAL)
```

## Adding a page

1. Create `dashboard/views/<module>.py` with a `render()` function that starts with `header("<key>", "<one-line purpose>")`.
2. Add a `PageSpec` to `PAGES` in `dashboard/navigation.py`, with a registered icon and a data label: `local`, `repository`, `integration` or `mixed`.
3. Add the key to `test_navigation_has_every_page_with_registered_icons`. The page is then smoke-tested by `test_every_page_renders_without_data`.

## Tests

- `tests/test_components.py`: tokens against the theme, contrast ratios, status and measurement models, tables, the provisioning form, and AppTest rendering of components.
- `tests/test_icons.py`: the registry against Streamlit's bundled icon list; no literal shortcodes or emoji.
- `tests/test_dashboard.py`: every page renders with and without data, role-based actions, notifications, the catalogue detail panel, and a full confirmation dialog.
- `tests/test_branding.py`: the logo and its fallback.
