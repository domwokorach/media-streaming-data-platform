# Google Material Symbols

The dashboard uses [Google Material Symbols](https://fonts.google.com/icons) for every functional icon: navigation, buttons, badges, alerts, dialogs and page headers. The only other graphic is the application logo ([design-system.md](design-system.md)).

## Installation

There is nothing to install. Streamlit (1.68 and later in this project) bundles the **Material Symbols Rounded** variable font and renders any `:material/<name>:` shortcode with it, in `icon=` arguments, `st.Page`, `st.badge` and Markdown. The font is served by the Streamlit server, so the browser makes no request to Google, and no individual icon files are downloaded or stored in this repository.

## The registry

Every icon comes from [`dashboard/components/icons.py`](../dashboard/components/icons.py):

```python
from dashboard.components.icons import icon

st.header("Data Products", icon=icon("database"))
st.button("Create Data Product", icon=icon("add_circle"))
st.button("Validate Configuration", icon=icon("fact_check"))
st.markdown(f"{icon('warning')} Events are waiting")
```

`icon()` raises `KeyError` for a name that is not in `REGISTRY`, so new icons are added deliberately and reviewed. The registry groups icons by category (Navigation, Data products, Infrastructure, Self-service, Pipelines, Monitoring, Security, Governance, CI/CD, Deployment, Teams, Documentation, Success, Warning, Failure, Status, Actions, Navigation controls, File management, Appearance, Notifications, Settings, Media, Cost management, and Lifecycle for the status model).

To add an icon:

1. Find it at [fonts.google.com/icons](https://fonts.google.com/icons) and copy its name (for example `cloud_sync`).
2. Add it to the right category in `REGISTRY`.
3. Run `python -m pytest tests/test_icons.py`. The test checks every registered name against the list bundled with the installed Streamlit (`streamlit.material_icon_names`) and Streamlit's own validator.

`tests/test_icons.py` also fails if a dashboard module hard-codes a `:material/...:` shortcode or contains an emoji.

The **Component Gallery** page (shown in demo mode, or with `PLATFORM_DEV_TOOLS=true`) lets you search the registry, preview icons and copy the `icon("...")` call.

## Styles, size, weight, colour and fill

Native Streamlit icons are always Rounded, unfilled, weight 400, and sized and coloured by the element that contains them. That is the default for the whole app.

For custom HTML, `icon_html()` gives full control:

```python
from dashboard.components.icons import icon_html

icon_html("database", label="Database", variant="outlined", size=24, weight=500,
          fill=True, colour="#2563EB")
```

| Option | Values |
| --- | --- |
| `variant` | `rounded` (bundled), `outlined`, `sharp` |
| `size` | 16, 20, 24, 32 px (the design system sizes) |
| `weight` | 100-700 |
| `fill` | `True` or `False` (the variable font's `FILL` axis) |
| `colour` | A hex colour |
| `label` | Accessible name and tooltip. Without it the icon is decorative (`aria-hidden`). |

Outlined and Sharp are not bundled with Streamlit. A component that uses them must include the stylesheet from `google_fonts_stylesheet()` in its `st.html` output, and only when `PLATFORM_ICON_FONTS=google` is set, because users' browsers then load the fonts from `fonts.googleapis.com`. The Component Gallery's **Icon styles** tab follows this rule. No production page uses Outlined or Sharp today. To avoid the third-party request, you could self-host the variable fonts from the [material-design-icons repository](https://github.com/google/material-design-icons/tree/master/variablefont) with Streamlit's static file serving; this is not implemented.

## Accessibility

- Icons never carry meaning alone. Status badges always include text (for example "Pending approval"), and buttons always have a text label.
- Badges and help icons have tooltips (`help=`) that explain the status.
- Decorative icons in custom HTML are hidden from assistive technology. Meaningful ones have `role="img"`, `aria-label` and `title`.

## Licensing

Material Symbols are © Google and licensed under the [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0). Streamlit (Apache 2.0) redistributes the Rounded font. This project does not redistribute icon files. If you self-host the fonts, keep the upstream licence file alongside them.
