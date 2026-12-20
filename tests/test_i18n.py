from jdr.i18n import available_locales, t


def test_francais_par_defaut() -> None:
    assert t("health.ok") == "Le serveur fonctionne."


def test_langue_absente_replie_sur_le_francais() -> None:
    assert t("health.ok", locale="de") == "Le serveur fonctionne."


def test_cle_inconnue_renvoie_la_cle() -> None:
    assert t("inconnue.cle") == "inconnue.cle"


def test_langues_disponibles() -> None:
    assert "fr" in available_locales()
