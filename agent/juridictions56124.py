"""5.6.124 (audit B123-04) : sièges des juridictions françaises, pour reconnaître en ENTIER un ressort au nom composé.

Constat de l'audit : « Tribunal judiciaire de Bourg en Bresse » était relevé « tribunal judiciaire de bourg », « Cour d'appel de Aix en
Provence » « cour d'appel de aix », « Saint Étienne » « saint ». Le ressort est désormais lu jusqu'à un séparateur ou un mot qui ne fait pas
partie d'un nom de lieu, puis confronté à cette liste : nom officiel s'il y figure ; sinon, un nom d'un seul mot est gardé tel quel et un
nom de plusieurs mots inconnu est marqué « à confirmer » (passage source montré, jamais un ressort tronqué présenté comme sûr).

Liste locale (aucun appel réseau) : sièges des cours d'appel et des cours administratives d'appel, et sièges des tribunaux judiciaires,
tribunaux de commerce (tribunaux des activités économiques) et tribunaux administratifs dont le nom compte plusieurs mots ou une graphie
particulière. Un siège absent d'un seul mot (« Lyon », « Nantes ») n'a pas besoin d'y figurer."""
import re

from .common import fold

SIEGES = (
    # cours d'appel
    'Agen', 'Aix-en-Provence', 'Amiens', 'Angers', 'Basse-Terre', 'Bastia', 'Besançon', 'Bordeaux', 'Bourges', 'Caen', 'Cayenne',
    'Chambéry', 'Colmar', 'Dijon', 'Douai', 'Fort-de-France', 'Grenoble', 'Limoges', 'Lyon', 'Metz', 'Montpellier', 'Nancy', 'Nîmes',
    'Nouméa', 'Orléans', 'Papeete', 'Paris', 'Pau', 'Poitiers', 'Reims', 'Rennes', 'Riom', 'Rouen', 'Saint-Denis', 'Toulouse', 'Versailles',
    # cours administratives d'appel (en plus des précédentes)
    'Marseille', 'Nantes',
    # sièges à nom composé ou à graphie particulière (tribunaux judiciaires, de commerce, administratifs)
    'Bourg-en-Bresse', 'Saint-Étienne', 'Châlons-en-Champagne', 'La Roche-sur-Yon', 'Le Puy-en-Velay', 'Boulogne-sur-Mer',
    'Charleville-Mézières', 'Clermont-Ferrand', 'Saint-Brieuc', 'Saint-Malo', 'Saint-Nazaire', 'Saint-Omer', 'Saint-Quentin',
    'Saint-Pierre', 'Saint-Gaudens', 'Saint-Laurent-du-Maroni', 'Le Mans', 'Le Havre', 'La Rochelle', "Les Sables-d'Olonne",
    'Lons-le-Saunier', 'Mont-de-Marsan', 'Bar-le-Duc', 'Bourgoin-Jallieu', 'Brive-la-Gaillarde', 'Chalon-sur-Saône',
    'Thonon-les-Bains', 'Villefranche-sur-Saône', 'Pointe-à-Pitre', 'Évry-Courcouronnes', 'Évry', 'Aix', 'Saint-Martin',
    'Charleville', 'Cergy-Pontoise', 'Le Creusot', 'Montluçon', 'Mâcon', 'Créteil', 'Nanterre', 'Bobigny', 'Pontoise', 'Meaux',
    'Melun', 'Fontainebleau', 'Béthune', 'Valenciennes', 'Dunkerque', 'Avesnes-sur-Helpe', 'Cambrai', 'Arras', 'Lille', 'Le Mans',
    'Sarreguemines', 'Thionville', 'Mulhouse', 'Strasbourg', 'Saverne', 'Épinal', 'Chaumont', 'Troyes', 'Auxerre', 'Sens', 'Nevers',
    'Moulins', 'Cusset', 'Aurillac', 'Le Puy', 'Rodez', 'Albi', 'Castres', 'Montauban', 'Cahors', 'Foix', 'Tarbes', 'Auch', 'Dax',
    'Bayonne', 'Périgueux', 'Bergerac', 'Libourne', 'Angoulême', 'Saintes', 'Niort', 'Guéret', 'Tulle', 'Châteauroux', 'Blois',
    'Tours', 'Chartres', 'Évreux', 'Dieppe', 'Lisieux', 'Alençon', 'Argentan', 'Cherbourg-en-Cotentin', 'Coutances', 'Laval',
    'Saumur', 'Cholet', 'Lorient', 'Vannes', 'Quimper', 'Brest', 'Morlaix', 'Guingamp', 'Draguignan', 'Toulon', 'Grasse', 'Nice',
    'Tarascon', 'Carpentras', 'Avignon', 'Digne-les-Bains', 'Gap', 'Ajaccio', 'Valence', 'Privas', 'Vienne', 'Annecy', 'Bonneville',
    'Albertville', 'Perpignan', 'Narbonne', 'Carcassonne', 'Béziers', 'Rodez', 'Mende', 'Alès', 'Belfort', 'Vesoul', 'Lure',
    'Montbéliard', 'Péronne', 'Senlis', 'Compiègne', 'Beauvais', 'Laon', 'Soissons', 'Mamoudzou', 'Saint-Pierre-et-Miquelon',
)


def cle(texte):
    """Forme de comparaison : sans accent, minuscules, espaces, tirets et apostrophes confondus."""
    return re.sub(r"[\s\-'’]+", ' ', fold(str(texte or '')).lower()).strip()


INDEX = {cle(s): s for s in SIEGES}
# mots qui ne font jamais partie d'un nom de lieu après son premier mot (le nom s'arrête là)
ARRET = frozenset(('rg', 'n', 'no', 'numero', 'chambre', 'section', 'audience', 'statuant', 'competent', 'competente', 'saisi', 'saisie',
                   'saisis', 'pole', 'service', 'cabinet', 'greffe', 'par', 'pour', 'qui', 'dans', 'lors', 'suivant', 'selon', 'rendu',
                   'rendue', 'date', 'le', 'du', 'au', 'aux', 'avec', 'et', 'ou', 'contre', 'entre', 'a'))
MAX_MOTS = 6


def lieu(candidat):
    """``candidat`` : texte plié qui suit « tribunal judiciaire de » ; rend ``(nom, sur)`` — nom officiel et vrai si le siège est
    reconnu (ou d'un seul mot) ; ``('', False)`` si rien d'exploitable."""
    mots = []
    for i, m in enumerate(re.findall(r"[a-z][a-z'’-]*", str(candidat or ''))):
        nu = m.strip("'’-")
        if any(c.isdigit() for c in nu) or (i and nu in ARRET) or len(mots) >= MAX_MOTS:
            break
        mots.append(nu)
    if not mots:
        return '', False
    for n in range(len(mots), 0, -1):                      # le plus long préfixe qui est un siège connu
        trouve = INDEX.get(cle(' '.join(mots[:n])))
        if trouve:
            return trouve, True
    if len(mots) == 1:
        return mots[0].capitalize(), True
    return ' '.join(mots[:4]), False                         # nom de plusieurs mots inconnu : à confirmer, jamais tronqué en silence


def libelle(type_juridiction, nom):
    """« tribunal judiciaire de bourg-en-bresse » (forme pliée, comme les repères relevés) et forme officielle « … de Bourg-en-Bresse »."""
    prep = "d'" if cle(nom)[:1] in 'aeiouy' else 'de '
    officiel = '%s %s%s' % (type_juridiction, prep, nom)
    return fold(officiel).lower(), officiel[:1].upper() + officiel[1:]
