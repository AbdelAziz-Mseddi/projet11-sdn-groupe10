"""Build the readable task reference from the coordination plan."""

from project_data import ROOT, TASKS

GROUPS = (
    ('COM', 'Coordination et contrats'),
    ('INF', 'Infrastructure et environnement'),
    ('CTL', 'Collecte et sondes'),
    ('DET', 'Détection'),
    ('RSK', 'Qualité de service et risque'),
    ('RTE', 'Routage'),
    ('FM', 'Installation des règles'),
    ('EVA', 'Évaluation'),
    ('INT', 'Validations d’intégration'),
    ('DOC', 'Rapport et remise'),
)


def task_link(task_id):
    return f'[{task_id}](#{task_id.lower()})'


def build():
    lines = [
        '# Fiches des tâches · Groupe 10',
        '',
        'Cette page décrit le résultat à livrer et la preuve attendue pour chaque '
        'tâche. Les états et blocages sont mis à jour dans le '
        '[Google Sheet](../coordination/ACCES.md). Le '
        '[dossier de conception](conception/Groupe%2010%20-%20Dossier%20de%20conception.pdf) '
        'décrit les choix techniques.',
        '',
        '## Trouver une tâche',
        '',
    ]
    for prefix, label in GROUPS:
        ids = [t['id'] for t in TASKS if t['id'].startswith(prefix + '-')]
        lines.append(f'- **{label}** · ' + ' · '.join(map(task_link, ids)))
    for prefix, label in GROUPS:
        lines += ['', f'## {label}']
        for task in TASKS:
            if not task['id'].startswith(prefix + '-'):
                continue
            folder = task['path'].rstrip('/')
            target = f'[{folder}](../{folder})' if (ROOT / folder).exists() else f'`{folder}`'
            dependencies = ', '.join(map(task_link, task['deps'])) or 'Aucun'
            lines += [
                '', f"### {task['id']}", '', f"**{task['title']}**", '',
                f"- **Responsable** — {task['owner']}",
                f'- **Prérequis** — {dependencies}',
                f"- **Résultat attendu** — {task['deliver']}",
                f"- **Preuve à fournir** — {task['proof']}",
                f"- **Relecture** — {task['review']}",
                f'- **Emplacement** — {target}',
            ]
    (ROOT / 'docs/taches.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')


if __name__ == '__main__':
    build()
