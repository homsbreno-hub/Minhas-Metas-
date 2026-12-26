"""Planilha Excel (.xlsx) escrita só com a biblioteca padrão: um arquivo zip com o XML do Office Open XML.

Sem fórmulas: todo texto vai como texto em linha (``inlineStr``), então um valor que começa com "=" nunca vira fórmula.
Dinheiro vai como número em reais com formato "R$ 1.234,56", horas como número decimal e datas como número de série do
Excel com formato "dd/mm/aaaa", para a pessoa poder somar, ordenar e filtrar no Excel. A data e a hora internas do zip são fixas: o mesmo conteúdo gera os mesmos bytes.
"""
import io
import re
import zipfile
from datetime import date
from xml.sax.saxutils import escape

MIME = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
# Estilos (índices de cellXfs em styles.xml): 0 normal, 1 dinheiro, 2 horas, 3 negrito, 4 título, 5 data.
STYLE = {'text': 0, 'money': 1, 'hours': 2, 'bold': 3, 'title': 4, 'date': 5}
EXCEL_EPOCH = date(1899, 12, 30)  # dia 0 do sistema de datas 1900 do Excel (já considera o 29/02/1900 que não existiu)
ZIP_TIME = (2026, 1, 1, 0, 0, 0)
# Caracteres de controle que o XML não aceita (o texto livre de uma descrição pode trazer um).
INVALID_XML = re.compile('[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]')
SHEET_NAME = re.compile(r'[\[\]:*?/\\]')


class Money:
    """Valor em centavos, escrito como reais com formato de moeda."""
    def __init__(self, cents):
        self.cents = int(cents)


class Hours:
    """Duração em minutos, escrita como horas decimais (3h30 = 3,5)."""
    def __init__(self, minutes):
        self.minutes = int(minutes)


class Date:
    """Dia (AAAA-MM-DD), escrito como número de série do Excel com formato dd/mm/aaaa: ordena e filtra como data."""
    def __init__(self, iso):
        self.day = date.fromisoformat(iso)

    @property
    def serial(self):
        return (self.day - EXCEL_EPOCH).days


class Bold(str):
    """Texto em negrito (cabeçalho de tabela)."""


class Title(str):
    """Texto de título, maior e em negrito."""


def column_letter(index):
    """0 → A, 25 → Z, 26 → AA."""
    letters = ''
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


def _text(value):
    return escape(INVALID_XML.sub('', str(value)))


def _cell(ref, value):
    if value is None or value == '':
        return ''
    if isinstance(value, Money):
        return f'<c r="{ref}" s="{STYLE["money"]}"><v>{value.cents / 100:.2f}</v></c>'
    if isinstance(value, Date):
        return f'<c r="{ref}" s="{STYLE["date"]}"><v>{value.serial}</v></c>'
    if isinstance(value, Hours):
        return f'<c r="{ref}" s="{STYLE["hours"]}"><v>{value.minutes / 60:.4f}</v></c>'
    if isinstance(value, bool):
        value = 'Sim' if value else 'Não'
    if isinstance(value, int):
        return f'<c r="{ref}"><v>{value}</v></c>'
    style = STYLE['title'] if isinstance(value, Title) else STYLE['bold'] if isinstance(value, Bold) else STYLE['text']
    styled = f' s="{style}"' if style else ''
    return f'<c r="{ref}" t="inlineStr"{styled}><is><t xml:space="preserve">{_text(value)}</t></is></c>'


def _sheet(rows, widths, freeze):
    body = []
    for number, row in enumerate(rows, start=1):
        cells = ''.join(_cell(column_letter(index) + str(number), value) for index, value in enumerate(row))
        body.append(f'<row r="{number}">{cells}</row>')
    view = ('<sheetViews><sheetView workbookViewId="0"><pane ySplit="{0}" topLeftCell="A{1}" activePane="bottomLeft" state="frozen"/>'
            '</sheetView></sheetViews>').format(freeze, freeze + 1) if freeze else '<sheetViews><sheetView workbookViewId="0"/></sheetViews>'
    cols = ''.join(f'<col min="{i + 1}" max="{i + 1}" width="{w}" customWidth="1"/>' for i, w in enumerate(widths or ()))
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            + view + '<sheetFormatPr defaultRowHeight="15"/>' + (f'<cols>{cols}</cols>' if cols else '')
            + '<sheetData>' + ''.join(body) + '</sheetData></worksheet>')


STYLES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
          '<numFmts count="3"><numFmt numFmtId="164" formatCode="&quot;R$&quot;\\ #,##0.00"/><numFmt numFmtId="165" formatCode="0.00"/>'
          '<numFmt numFmtId="166" formatCode="dd/mm/yyyy"/></numFmts>'
          '<fonts count="3"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font>'
          '<font><b/><sz val="14"/><name val="Calibri"/></font></fonts>'
          '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
          '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
          '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
          '<cellXfs count="6"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
          '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
          '<xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
          '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
          '<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
          '<xf numFmtId="166" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs>'
          '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')


def workbook(sheets, title='Planilha'):
    """Bytes de um .xlsx. ``sheets`` é uma lista de ``(nome, linhas, larguras, linhas_fixas)``.

    Cada linha é uma lista de células: texto (``str``, ``Bold``, ``Title``), inteiro, ``Money``, ``Hours``, ``Date`` ou ``None``.
    """
    names = []
    for name, *_ in sheets:
        clean = SHEET_NAME.sub(' ', str(name)).strip()[:31] or 'Planilha'
        if clean in names:
            raise ValueError('Nome de aba repetido na planilha.')
        names.append(clean)
    files = {
        '[Content_Types].xml': ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                                '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                                '<Default Extension="xml" ContentType="application/xml"/>'
                                '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                                '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                                '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
                                '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>'
                                + ''.join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                                          for i in range(1, len(sheets) + 1)) + '</Types>'),
        '_rels/.rels': ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
                        '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/>'
                        '</Relationships>'),
        'docProps/core.xml': ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                              '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
                              'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>' + _text(title) + '</dc:title></cp:coreProperties>'),
        'docProps/app.xml': ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                             '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
                             '<Application>Minhas metas</Application></Properties>'),
        'xl/workbook.xml': ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                            + ''.join(f'<sheet name="{_text(name)}" sheetId="{i}" r:id="rId{i}"/>' for i, name in enumerate(names, start=1))
                            + '</sheets></workbook>'),
        'xl/_rels/workbook.xml.rels': ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                                       '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                                       + ''.join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>'
                                                 for i in range(1, len(sheets) + 1))
                                       + f'<Relationship Id="rId{len(sheets) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
                                       '</Relationships>'),
        'xl/styles.xml': STYLES,
    }
    for i, (_, rows, widths, freeze) in enumerate(sheets, start=1):
        files[f'xl/worksheets/sheet{i}.xml'] = _sheet(rows, widths, freeze)
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            info = zipfile.ZipInfo(name, ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, content.encode('utf-8'))
    return out.getvalue()
