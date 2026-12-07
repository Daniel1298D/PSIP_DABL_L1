"""Shared IOP symbology. Importing this module never changes the Qt platform."""
# Dokładne liczby dziesiętne ograniczają błędy przy budowie przedziałów.
from decimal import Decimal

# Klasy kolorów i symboli do rysowania siatki.
from qgis.PyQt.QtGui import QColor
from qgis.core import (
    QgsClassificationEqualInterval, QgsFillSymbol, QgsGradientColorRamp,
    QgsGradientStop, QgsGraduatedSymbolRenderer, QgsProperty, QgsRendererRange,
    QgsSymbolLayer,
)

# Domyślna paleta: minimum czerwone, zero białe, maksimum zielone.
DEFAULT_IOP_COLORS = ('#ff0000', '#ffffff', '#008000')


# Tworzenie płynnego przejścia między trzema wybranymi kolorami.
def color_ramp(colors, zero_position):
    # Przepisanie kodów HEX na kolory rozumiane przez QGIS.
    low, zero, high = (QColor(color) for color in colors)
    return QgsGradientColorRamp(low, high, False, [QgsGradientStop(zero_position, zero)])


# Symbol wypełnienia heksagonu z cienkim szarym obrysem.
def fill_symbol(color, attribute, zero_color=None):
    symbol = QgsFillSymbol.createSimple({
        'color': color, 'outline_color': '#b3b3b3', 'outline_width': '0.025',
    })
    # Dokładnie zero może otrzymać własny kolor niezależnie od przedziału.
    if zero_color is not None:
        # Warunek QGIS wybiera kolor zera albo zwykły kolor bieżącej klasy.
        expression = f"""CASE WHEN "{attribute}" = 0 THEN '{zero_color}' ELSE '{color}' END"""
        # Podłączenie wyrażenia do koloru wypełnienia.
        symbol.symbolLayer(0).setDataDefinedProperty(
            QgsSymbolLayer.PropertyFillColor, QgsProperty.fromExpression(expression))
    return symbol


# Budowanie równych przedziałów dla skali symetrycznej wokół zera.
def renderer(lower: Decimal, upper: Decimal, classes: int, attribute='iop', *, colors=DEFAULT_IOP_COLORS):
    """Equal intervals on a symmetric scale with a separate color for exactly zero."""
    # Kontrola, czy granice są przeciwne, a klas jest co najmniej dwie.
    if lower >= 0 or upper != -lower or classes < 2:
        raise ValueError('The diverging scale must be symmetric around zero')
    # Obliczenie szerokości pojedynczego przedziału.
    step = (upper - lower) / classes
    ramp = color_ramp(colors, 0.5)
    ranges = []
    # Utworzenie kolejnych klas od minimum do maksimum.
    for i in range(classes):
        # Dolna i górna granica bieżącej klasy.
        start, end = lower + i * step, lower + (i + 1) * step
        # Dobranie odcienia z palety zgodnie z położeniem na skali.
        color = ramp.color(i / (classes - 1)).name()
        symbol = fill_symbol(color, attribute, colors[1])
        # Powiązanie granic klasy, symbolu i podpisu w legendzie.
        ranges.append(QgsRendererRange(float(start), float(end), symbol,
                                       f'{start:+.3f} — {end:+.3f}'.replace('.', ',')))
    # Kolorowanie warstwy według wybranego atrybutu.
    result = QgsGraduatedSymbolRenderer(attribute, ranges)
    # Oznaczenie klasyfikacji jako podziału na równe przedziały.
    result.setClassificationMethod(QgsClassificationEqualInterval())
    result.updateColorRamp(ramp)
    return result


# Własna skala ma po 10 klas ujemnych i dodatnich.
def custom_renderer(lower: Decimal, upper: Decimal, attribute: str, *, colors=DEFAULT_IOP_COLORS):
    """Use ten classes on each side of zero; clip outside values in the display only."""
    # Minimum musi być ujemne, maksimum dodatnie, a całość mieścić się w -1..1.
    if not Decimal('-1') <= lower < 0 < upper <= Decimal('1'):
        raise ValueError('Zakres musi spełniać −1 ≤ minimum < 0 < maksimum ≤ 1.')
    # Położenie zera na skali może być inne niż połowa przy niesymetrycznych granicach.
    zero_position = float(-lower / (upper - lower))
    ramp = color_ramp(colors, zero_position)
    ranges = []
    # Osobne przejście przez ujemną i dodatnią część skali.
    for left, right, negative in ((lower, Decimal(0), True), (Decimal(0), upper, False)):
        step = (right - left) / 10
        for index in range(10):
            # Dolna i górna granica bieżącej klasy.
            start, end = left + index * step, left + (index + 1) * step
            if negative:
                # Wybranie odcienia z właściwej strony koloru zera.
                color_position = zero_position * index / 10
            else:
                # Wybranie odcienia z właściwej strony koloru zera.
                color_position = zero_position + (1 - zero_position) * (index + 1) / 10
            # Dobranie odcienia z palety zgodnie z położeniem na skali.
            color = ramp.color(color_position).name()
            # Specjalny kolor zera stosujemy do klas dotykających wartości zero.
            zero_color = colors[1] if index == (9 if negative else 0) else None
            symbol = fill_symbol(color, attribute, zero_color)
            # Powiązanie granic klasy, symbolu i podpisu w legendzie.
            ranges.append(QgsRendererRange(float(start), float(end), symbol,
                                           f'{start:+.4f} — {end:+.4f}'.replace('.', ',')))
    # Wartość poza zakresem dostaje kolor krańcowy bez zmiany wartości w bazie.
    result = QgsGraduatedSymbolRenderer(f'clamp({lower}, "{attribute}", {upper})', ranges)
    # Zapisanie palety razem z gotowym stylem.
    result.setSourceColorRamp(ramp)
    return result
