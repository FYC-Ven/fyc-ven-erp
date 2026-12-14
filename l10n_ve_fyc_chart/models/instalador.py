from odoo import SUPERUSER_ID, api, models
from odoo.exceptions import AccessError


class FycInstalador(models.AbstractModel):
    """Puerta de entrada para el script de la laptop (API externa JSON-2). Solo administradores."""

    _name = "fyc.instalador"
    _description = "Instalador de una base nueva de FYC"

    def _solo_administrador(self):
        if not (self.env.is_superuser() or self.env.user.has_group("base.group_system")):
            raise AccessError(self.env._("Solo un administrador puede usar el instalador."))

    @api.model
    def diagnostico(self):
        """Estado de la base: módulos, compañías, datos de ejemplo. No cambia nada."""
        self._solo_administrador()
        from ..instalacion import diagnostico
        # Como en el Shell: con el superusuario, para ver todas las compañías sin reglas de acceso de por medio.
        return diagnostico(self.with_user(SUPERUSER_ID).env)

    @api.model
    def ejecutar(self, dry_run=True):
        """Crea las compañías y carga el plan. Con dry_run=True hace todo y no guarda nada."""
        self._solo_administrador()
        from ..instalacion import instalar_fyc
        lineas = []
        # Como en el Shell: con el superusuario. El administrador no tiene acceso a una compañía recién
        # creada y las reglas multicompañía le impedirían cargarle el plan.
        instalar_fyc(self.with_user(SUPERUSER_ID).env, dry_run=bool(dry_run), salida=lineas.append)
        return "\n".join(lineas)
