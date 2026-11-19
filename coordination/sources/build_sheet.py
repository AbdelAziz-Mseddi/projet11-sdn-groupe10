from pathlib import Path
from collections import Counter
import json
from openpyxl import Workbook,load_workbook
from openpyxl.styles import Font,PatternFill,Alignment
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.formatting.rule import FormulaRule
from openpyxl.workbook.properties import CalcProperties
from project_data import ROOT,TASKS,GATES,OWNERS,REPO_URL
OUT=ROOT/'coordination';OUT.mkdir(exist_ok=True)
wb=Workbook();wb.remove(wb.active)
NAVY='102D3B';TEAL='008873';MINT='EAF6F1';LIGHT='F1F5F7';GOLD='FFF1D6'
def setup(name,title,headers,widths):
 w=wb.create_sheet(name);w.sheet_view.showGridLines=False
 n=len(headers);w.merge_cells(start_row=1,start_column=1,end_row=1,end_column=n);w.cell(1,1,title).font=Font(name='Calibri',size=19,bold=True,color=NAVY)
 w.row_dimensions[1].height=32
 w.merge_cells(start_row=2,start_column=1,end_row=2,end_column=n);w.cell(2,1,'Groupe 10 · Projet 11 · Remise définitive : 30 novembre 2026 · Suivi par dépendances, sans échéances par tâche.').font=Font(size=11,color=TEAL)
 for i,h in enumerate(headers,1):
  c=w.cell(5,i,h);c.fill=PatternFill('solid',fgColor=NAVY);c.font=Font(bold=True,color='FFFFFF');c.alignment=Alignment(wrap_text=True,vertical='center')
 for i,width in enumerate(widths,1):w.column_dimensions[__import__('openpyxl').utils.get_column_letter(i)].width=width
 w.row_dimensions[5].height=32;w.freeze_panes='D6'
 w.sheet_properties.pageSetUpPr.fitToPage=True;w.page_setup.orientation='landscape';w.page_setup.paperSize=w.PAPERSIZE_A3;w.page_setup.fitToWidth=1;w.page_setup.fitToHeight=0
 return w
def finish(w,end,n):
 w.auto_filter.ref=f'A5:{__import__("openpyxl").utils.get_column_letter(n)}{end}'
 for row in w.iter_rows(min_row=6,max_row=end,max_col=n):
  for c in row:
   c.font=Font(name='Calibri',size=11,color=NAVY);c.alignment=Alignment(vertical='top',wrap_text=True)
   if c.row%2==0:c.fill=PatternFill('solid',fgColor=LIGHT)
  w.row_dimensions[row[0].row].height=70
 w.print_title_rows='1:5'
def dropdown(w,col,values):
 dv=DataValidation(type='list',formula1='"'+','.join(values)+'"');dv.errorTitle='Valeur à choisir';dv.error='Utiliser une valeur de la liste.';dv.showErrorMessage=True;dv.errorStyle='stop';dv.allow_blank=True
 w.add_data_validation(dv);dv.add(f'{col}6:{col}1000')
w=setup('Tâches','Réalisation · tâches et dépendances',['ID','Tâche','Responsable','Dépend de','Résultat attendu','Vérification / preuve','Relecteur','État','Prérequis','Blocage','Prochaine action','Lien preuve / PR','Dossier du code','Passage','Dernière mise à jour'],[14,43,18,27,53,56,24,25,24,35,42,35,35,14,22])
rows={t['id']:i for i,t in enumerate(TASKS,6)}
for row,t in enumerate(TASKS,6):
 ready='="Prête"' if not t['deps'] else '=IF(AND('+','.join(f'H{rows[d]}="Terminé"' for d in t['deps'])+'),"Prête","En attente")'
 values=[t['id'],t['title'],t['owner'],', '.join(t['deps']),t['deliver'],t['proof'],t['review'],'À faire',ready,'','Définir la première vérification et commencer sur données de test si possible.','',REPO_URL+'/tree/main/'+t['path'],t['gate'],'']
 for c,v in enumerate(values,1):w.cell(row,c,v)
 w.cell(row,13).hyperlink=values[12];w.cell(row,13).style='Hyperlink'
end=5+len(TASKS);finish(w,end,15)
w.cell(3,1,'Total');w.cell(3,2,len(TASKS));w.cell(3,3,'Terminées');w.cell(3,4,f'=COUNTIF(H6:H{end},"Terminé")');w.cell(3,5,'À vérifier / intégrer');w.cell(3,6,f'=COUNTIF(H6:H{end},"À vérifier / intégrer")')
dropdown(w,'C',OWNERS);dropdown(w,'H',['À faire','En cours','À vérifier / intégrer','Terminé'])
for status,color in [('Terminé','DDF2E5'),('En cours','E2EFFA'),('À vérifier / intégrer','FFF1D6')]:
 w.conditional_formatting.add(f'H6:H1000',FormulaRule(formula=[f'H6="{status}"'],fill=PatternFill('solid',fgColor=color)))
w.conditional_formatting.add('J6:J1000',FormulaRule(formula=['J6<>""'],fill=PatternFill('solid',fgColor='FADDDD')))
w=setup('Blocages et décisions','Blocages et décisions · un historique commun',['ID','Type','Sujet','Signalé par','Personne attendue','Tâches concernées','Action / décision','État','Preuve / lien','Dernière mise à jour'],[15,20,48,20,24,28,74,25,40,24])
decisions=[
['DEC-01','Décision','Référence de conception','Équipe','Tous','COM-01','Le PDF Groupe 10 déposé est la référence ; toute divergence est discutée et consignée.','Retenue en conception','',''],
['DEC-02','Décision','Charge et arcs surveillés','Équipe','Oussema, Kallel','CTL-02, RSK-01, RSK-03','8 arcs de transit surveillés ; charge extérieure = données hors sondes moins le service.','Retenue en conception','',''],
['DEC-03','Décision','Branche et génération communes','Équipe','Nour, Seifeddine','RTE-01, RTE-04, FM-03','Même branche aller-retour, coût conjoint et génération unique ; succès après vérification.','Retenue en conception','',''],
['DEC-04','Décision','Récupération et campagne','Équipe','Ameni, Kallel','EVA-01, RSK-05','0,15 mesure la récupération ; B1/B2/B3 = 150 essais uniques de 300 s.','Retenue en conception','',''],
['DEC-05','Décision','Rôles du PDF, du Sheet et du dépôt','Équipe','Tous','COM-02','PDF = référence ; Sheet = états ; GitHub = code et preuves. Éviter un deuxième tableau de suivi concurrent.','Retenue en conception','','']]
for r,values in enumerate(decisions,6):
 for c,v in enumerate(values,1):w.cell(r,c,v)
finish(w,20,10);dropdown(w,'B',['Blocage','Décision']);dropdown(w,'H',['Ouvert','En cours','Résolu','Retenue en conception','À confirmer','Remplacée'])
w=setup('Intégration finale','Intégration · critères de passage et remise',['Passage','Objectif','Tâches requises','Critère observable','Responsable','Vérificateur','État calculé','Preuve / lien','Blocage / remarque'],[15,34,36,70,20,30,25,42,45])
for r,(id,title,deps,criterion) in enumerate(GATES,6):
 required=deps.split();ready='=IF(AND('+','.join(f"'Tâches'!H{rows[d]}=\"Terminé\"" for d in required)+'),"Prêt à vérifier","En attente")'
 values=[id,title,', '.join(required),criterion,'Nour','Membres concernés',ready,'','La preuve de passage doit être relue ; cet état ne signifie pas une validation automatique.']
 for c,v in enumerate(values,1):w.cell(r,c,v)
finish(w,12,9)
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
