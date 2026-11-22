from pathlib import Path
import json
from openpyxl import Workbook,load_workbook
from openpyxl.styles import Font,PatternFill,Alignment
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.formatting.rule import FormulaRule
from openpyxl.workbook.properties import CalcProperties
from project_data import ROOT,TASKS,GATES,OWNERS,REPO_URL
OUT=ROOT/'coordination';OUT.mkdir(exist_ok=True)
wb=Workbook();wb.remove(wb.active)
NAVY = '102D3B'
TEAL = '008873'
LIGHT = 'F1F5F7'
MINT = 'EAF6F1'
WHITE = 'FFFFFF'


def fill(color):
    return PatternFill('solid', fgColor=color)


def band(w, row, first, last, value, background, foreground, size=11, bold=False):
    w.merge_cells(start_row=row, start_column=first, end_row=row, end_column=last)
    cell = w.cell(row, first, value)
    cell.fill = fill(background)
    cell.font = Font(name='Calibri', size=size, bold=bold, color=foreground)
    cell.alignment = Alignment(horizontal='left', vertical='center', indent=1)


def setup(name, title, headers, widths, visible=None, freeze='B6'):
    w = wb.create_sheet(name)
    w.sheet_view.showGridLines = False
    w.sheet_properties.tabColor = TEAL if name == 'Tâches' else '557783'
    visible = visible or len(headers)
    band(w, 1, 1, visible, title, NAVY, WHITE, size=18, bold=True)
    band(w, 2, 1, visible, 'Groupe 10   /   Projet 11   /   Remise le 30 novembre 2026', LIGHT, TEAL)
    w.row_dimensions[1].height = 34
    w.row_dimensions[2].height = 24
    w.row_dimensions[3].height = 24
    w.row_dimensions[4].height = 25
    w.row_dimensions[5].height = 29
    for i, (header, width) in enumerate(zip(headers, widths, strict=True), 1):
        cell = w.cell(5, i, header)
        cell.fill = fill(NAVY)
        cell.font = Font(name='Calibri', bold=True, color=WHITE)
        cell.alignment = Alignment(wrap_text=True, vertical='center', indent=1)
        w.column_dimensions[get_column_letter(i)].width = width
    w.freeze_panes = freeze
    w.sheet_properties.pageSetUpPr.fitToPage = True
    w.page_setup.orientation = 'landscape'
    w.page_setup.paperSize = w.PAPERSIZE_A3
    w.page_setup.fitToWidth = 1
    w.page_setup.fitToHeight = 0
    return w


def finish(w, end, columns, height=48):
    w.auto_filter.ref = f'A5:{get_column_letter(columns)}{end}'
    for row in w.iter_rows(min_row=6, max_row=end, max_col=columns):
        for cell in row:
            cell.font = Font(name='Calibri', size=11, color=NAVY, bold=cell.column == 1)
            cell.alignment = Alignment(vertical='center', wrap_text=True, indent=1)
            if cell.row % 2 == 0:
                cell.fill = fill(LIGHT)
        w.row_dimensions[row[0].row].height = height
    w.print_title_rows = '1:5'


def dropdown(w, column, values):
    rule = DataValidation(type='list', formula1='"' + ','.join(values) + '"')
    rule.errorTitle = 'Valeur à choisir'
    rule.error = 'Utiliser une valeur de la liste.'
    rule.showErrorMessage = True
    rule.errorStyle = 'stop'
    rule.allow_blank = True
    w.add_data_validation(rule)
    rule.add(f'{column}6:{column}1000')


def highlight(w, column, formula, color):
    w.conditional_formatting.add(
        f'{column}6:{column}1000', FormulaRule(formula=[formula], fill=fill(color))
    )


end = 5 + len(TASKS)


def completed(task_id, prefix=''):
    return f'COUNTIFS({prefix}$A$6:$A${end},"{task_id}",{prefix}$D$6:$D${end},"Terminé")=1'


w = setup(
    'Tâches', 'Suivi des tâches',
    ['ID', 'Tâche', 'Responsable', 'État', 'Prérequis', 'Prochaine action', 'Blocage',
     'Lien preuve / PR', 'Dépend de', 'Résultat attendu', 'Vérification / preuve',
     'Relecteur', 'Dossier du code', 'Passage', 'Dernière mise à jour'],
    [13, 36, 17, 24, 15, 35, 24, 24, 24, 40, 44, 19, 33, 12, 21],
    visible=8, freeze='C6',
)
rows = {t['id']: i for i, t in enumerate(TASKS, 6)}
for row, task in enumerate(TASKS, 6):
    checks = ','.join(completed(dep) for dep in task['deps'])
    ready = f'=IF(AND({checks}),"Prête","En attente")' if checks else '="Prête"'
    values = [
        task['id'], task['title'], task['owner'], 'À faire', ready, '', '', '',
        ', '.join(task['deps']), task['deliver'], task['proof'], task['review'],
        'Ouvrir sur GitHub', task['gate'], '',
    ]
    for column, value in enumerate(values, 1):
        w.cell(row, column, value)

finish(w, end, 15, height=54)
for row, task in enumerate(TASKS, 6):
    task_id = w.cell(row, 1)
    task_id.hyperlink = REPO_URL + '/blob/main/docs/taches.md#' + task['id'].lower()
    task_id.font = Font(name='Calibri', size=11, color='006C8A', bold=True, underline='single')
    code = w.cell(row, 13)
    code.hyperlink = REPO_URL + '/tree/main/' + task['path']
    code.font = Font(name='Calibri', size=11, color='006C8A', underline='single')

band(w, 3, 1, 2, f'{len(TASKS)} tâches', MINT, NAVY, bold=True)
band(w, 3, 3, 4, f'=COUNTIF(D6:D{end},"Terminé")&" terminées"', MINT, NAVY, bold=True)
band(w, 3, 5, 6, f'=COUNTIF(D6:D{end},"En cours")&" en cours"', MINT, NAVY, bold=True)
band(w, 3, 7, 8, f'=COUNTIFS(E6:E{end},"Prête",D6:D{end},"À faire")&" à démarrer"', MINT, NAVY, bold=True)
band(w, 4, 1, 8, 'Filtre par responsable, puis mets à jour ton état et ta prochaine action. Les détails de chaque tâche sont à droite.', WHITE, NAVY)
w.sheet_properties.outlinePr.summaryRight = False
w.column_dimensions.group('I', 'O', hidden=True)
w.column_dimensions['H'].collapsed = True
dropdown(w, 'C', OWNERS)
dropdown(w, 'D', ['À faire', 'En cours', 'À vérifier / intégrer', 'Terminé'])
for status, color in [('Terminé', 'DDF2E5'), ('En cours', 'E2EFFA'), ('À vérifier / intégrer', 'FFF1D6')]:
    highlight(w, 'D', f'D6="{status}"', color)
highlight(w, 'E', 'E6="Prête"', MINT)
highlight(w, 'G', 'G6<>""', 'FADDDD')

w=setup('Blocages et décisions','Blocages et décisions · un historique commun',['ID','Type','Sujet','Signalé par','Personne attendue','Tâches concernées','Action / décision','État','Preuve / lien','Dernière mise à jour'],[15,20,48,20,24,28,74,25,40,24])
decisions=[
['DEC-01','Décision','Référence de conception','Équipe','Tous','COM-01','Le PDF Groupe 10 déposé est la référence ; toute divergence est discutée et consignée.','Retenue en conception','',''],
['DEC-02','Décision','Charge et arcs surveillés','Équipe','Oussema, Kallel','CTL-02, RSK-01, RSK-03','8 arcs de transit surveillés ; charge extérieure = données hors sondes moins le service.','Retenue en conception','',''],
['DEC-03','Décision','Branche et génération communes','Équipe','Nour, Seifeddine','RTE-01, RTE-04, FM-03','Même branche aller-retour, coût conjoint et génération unique ; succès après vérification.','Retenue en conception','',''],
['DEC-04','Décision','Récupération et campagne','Équipe','Ameni, Kallel','EVA-01, RSK-05','0,15 mesure la récupération ; B1/B2/B3 = 150 essais uniques de 300 s.','Retenue en conception','',''],
['DEC-05','Décision','Rôles du PDF, du Sheet et du dépôt','Équipe','Tous','COM-02','PDF = référence ; Sheet = états ; GitHub = code et preuves. Éviter un deuxième tableau de suivi concurrent.','Retenue en conception','','']]
for r,values in enumerate(decisions,6):
 for c,v in enumerate(values,1):w.cell(r,c,v)
band(w, 4, 1, 10, 'Ajoute une ligne si un blocage demande une décision ou une action de l’équipe.', WHITE, NAVY)
finish(w, 20, 10, height=52)
dropdown(w,'B',['Blocage','Décision']);dropdown(w,'H',['Ouvert','En cours','Résolu','Retenue en conception','À confirmer','Remplacée'])
w=setup('Intégration finale','Intégration · critères de passage et remise',['Passage','Objectif','État calculé','Critère observable','Tâches requises','Responsable','Vérificateur','Preuve / lien','Blocage / remarque'],[13,31,20,47,26,16,21,23,25])
tasks_by_id = {task['id']: task for task in TASKS}
for row, (gate_id, title, deps, criterion) in enumerate(GATES, 6):
    required = deps.split()
    checks = ','.join(completed(dep, "'Tâches'!") for dep in required)
    ready = f'=IF(AND({checks}),"Prêt à vérifier","En attente")'
    lead = tasks_by_id[required[0]]
    values = [
        gate_id, title, ready, criterion, ', '.join(required),
        lead['owner'], lead['review'], '', '',
    ]
    for column, value in enumerate(values, 1):
        w.cell(row, column, value)
band(w, 4, 1, 9, 'Quand une étape est prête, vérifie le critère et ajoute le lien vers la preuve.', WHITE, NAVY)
finish(w, 12, 9, height=54)
highlight(w, 'C', 'C6="Prêt à vérifier"', MINT)
wb.calculation=CalcProperties(calcId=191029,fullCalcOnLoad=True)
file=OUT/'Groupe 10 - Suivi de réalisation.xlsx';wb.save(file)
# Vérification de structure ; aucune case n'est déclarée terminée par génération.
r=load_workbook(file);assert r.sheetnames==['Tâches','Blocages et décisions','Intégration finale'];assert r['Tâches'].max_row==end
for id,t in [(t['id'],t) for t in TASKS]:
 for dep in t['deps']:assert dep in rows,(id,dep)
visited=set();active=set()
def visit(id):
 assert id not in active,'Cycle : '+id
 if id in visited:return
 active.add(id)
 for dep in next(t['deps'] for t in TASKS if t['id']==id):visit(dep)
 active.remove(id);visited.add(id)
for id in rows:visit(id)
(OUT/'tasks.json').write_text(json.dumps(TASKS,ensure_ascii=False,indent=2)+'\n')
print(str(file),len(TASKS),'tâches ; dépendances sans cycle ; 3 onglets.')
