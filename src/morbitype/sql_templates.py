"""Load named DuckDB statements from package-local Jinja templates."""

from jinja2 import Environment, PackageLoader, StrictUndefined
from jinja2.environment import TemplateModule


def load_queries(package: str, template: str) -> TemplateModule:
    environment = Environment(
        loader=PackageLoader(package, "sql"),
        autoescape=False,
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    return environment.get_template(template).module
