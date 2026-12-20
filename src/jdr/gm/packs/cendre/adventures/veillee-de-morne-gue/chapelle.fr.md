# Scène : la vieille chapelle

## Ce que savent les joueurs
Une chapelle de pierre à demi engloutie par le marais, toit crevé, vitraux noircis. De la lumière
filtre par les fentes, et une psalmodie monte de l'intérieur.

## Le secret du MJ
- Trois sectateurs (`cultist`) et leur meneur, **Mère Ysolde** (`zealot`, nommez-la), veulent
  relever tous les morts de Morne-Gué pour « offrir le village à la nuit ». Odon est là, vivant,
  ligoté devant l'autel : il doit être le dernier sacrifice.
- Assister au rite ou toucher l'autel souillé : `taint_test` (serious). Voir ce qu'Ysolde a fait
  des corps : `fear_test` (serious).
- Une approche discrète (Discrétion, `stealth`, hard) permet d'agir avant le combat : libérer
  Odon, ou frapper les premiers. Ysolde ne se rend pas ; les sectateurs fuient si elle tombe.
- Si Ysolde est vaincue avant la fin du rite, les mort-levés du village s'effondrent pour de bon.
  Sinon, Morne-Gué connaîtra une très mauvaise nuit.

## Fin de la scène
C'est la fin de l'aventure. Quand le sort de la chapelle est réglé (rite brisé, fuite, ou
défaite), appelle `end_adventure` avec un épilogue : ce que devient Morne-Gué, Odon, le père
Aubin, et ce que les personnages emportent de cette nuit (séquelles, troubles, stigmates).
