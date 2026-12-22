"""Accès administrateur : empreinte du mot de passe, sessions, essais limités."""

import pytest

from eticalsearch import admin

EMPREINTE = admin.empreinte("un mot de passe solide")


def test_empreinte_verifiee_et_salee():
    assert admin.verifier("un mot de passe solide", EMPREINTE)
    assert not admin.verifier("un mot de passe solid", EMPREINTE)
    assert admin.empreinte("un mot de passe solide") != EMPREINTE  # sel différent
    assert "$" not in EMPREINTE and " " not in EMPREINTE  # se copie tel quel dans .env


def test_empreinte_illisible_refusee():
    for mauvaise in ("", "scrypt:1:2", "md5:a:b:c:d:e", "scrypt:x:8:1:AAAA:AAAA"):
        assert not admin.verifier("x", mauvaise)


def test_ferme_sans_empreinte():
    a = admin.Acces(None)
    assert not a.ouvert and a.connecter("x") is None and not a.valide("x")
    assert not admin.Acces("  ").ouvert


def test_session_puis_deconnexion_et_expiration():
    t = [0.0]
    a = admin.Acces(EMPREINTE, horloge=lambda: t[0])
    assert a.connecter("faux") is None
    jeton = a.connecter("un mot de passe solide")
    assert jeton and a.valide(jeton) and not a.valide("autre") and not a.valide(None)
    a.deconnecter(jeton)
    assert not a.valide(jeton)
    jeton = a.connecter("un mot de passe solide")
    t[0] += admin.Acces.DUREE_S + 1
    assert not a.valide(jeton)


def test_trop_d_essais():
    t = [0.0]
    a = admin.Acces(EMPREINTE, horloge=lambda: t[0])
    for _ in range(admin.Acces.ESSAIS):
        assert a.connecter("faux") is None
    with pytest.raises(admin.TropDEssais):
        a.connecter("un mot de passe solide")  # même le bon : on attend
    t[0] += admin.Acces.FENETRE_S + 1
    assert a.connecter("un mot de passe solide")
