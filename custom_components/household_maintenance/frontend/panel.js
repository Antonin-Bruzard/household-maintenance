// Household Maintenance — Home Assistant sidebar panel.
// Plain Web Component, no build step and no network dependency besides the
// authenticated Home Assistant WebSocket connection (`hass`).
//
// Every user: task list (computed order or by due date), search, status and
// area filters, details with history, the Fait button with an optional duration,
// and the recommendations of the tasks linked to a catalog template.
// Administrators only (`hass.user.is_admin`): create, edit, trigger, delete,
// the task catalog and its activation (single or grouped), and frequency
// proposals. The admin controls are not rendered at all for other users.
//
// Every label goes through the I18N dictionary at the top of this file, in
// French or English, chosen by `hass.locale.language` (any `fr*` gives French,
// anything else English). Dates and numbers use the user's locale (`Intl`).

const REFRESH_INTERVAL_MS = 5 * 60 * 1000;
const ALL_AREAS = "__all__";
const NO_AREA = "__none__";
const ACTUAL_MINUTES = [1, 1440];
const ESTIMATED_MINUTES = [1, 600];
const MAX_ACTIVATION_ITEMS = 50;
const GRACE_DAYS_RANGE = [0, 365];
const UNDO_TTL_MS = 60 * 1000;
const MINUTE_SHORTCUTS = [5, 10, 15, 30];
const POSTPONE_DAYS = { tomorrow: 1, three_days: 3, one_week: 7 };

const STATUS_VALUES = ["all", "overdue", "due_today", "due", "upcoming", "scheduled", "unscheduled", "dormant", "done"];
const SORT_VALUES = ["computed", "due"];
const RECURRENCE_VALUES = ["interval", "weekly", "once", "triggered"];
const EFFORT_VALUES = ["low", "medium", "high"];
const CATEGORY_VALUES = ["kitchen", "bathroom", "floors", "laundry", "waste", "outdoor", "equipment", "safety", "pets"];
const ENTITY_ID_RE = /^[a-z0-9_]+\.[a-z0-9_]+$/;

const I18N = {
  fr: {
    "app.title": "Maintenance",
    "tab.tasks": "Tâches",
    "tab.catalog": "Catalogue",
    "tabs.aria": "Sections du panneau",

    "search.placeholder": "Titre de la tâche",
    "search.label": "Rechercher",
    "filter.status": "Statut",
    "filter.area": "Zone",
    "filter.sort": "Tri",
    "filters.aria": "Recherche et filtres",
    "filter.allAreas": "Toutes les zones",
    "filter.noArea": "Sans zone",
    "filter.newTask": "Nouvelle tâche",
    "list.aria": "Tâches",
    "list.loading": "Chargement…",
    "list.taskOne": "tâche",
    "list.taskMany": "tâches",
    "list.shownOne": "tâche affichée",
    "list.shownMany": "tâches affichées",
    "list.of": "sur",
    "list.noMatch": "Aucune tâche ne correspond à la recherche.",
    "list.noStatus": "Aucune tâche pour ce statut.",
    "list.noArea": "Sans zone",
    "list.estimated": "≈ {min} min",
    "list.assignees": "Responsables : {names}",
    "list.details": "Détails",
    "list.hideDetails": "Masquer le détail",
    "list.risk": "Risque concret",
    "list.done": "Fait",
    "list.minutesPlaceholder": "min",
    "list.minutesAria": "Durée réelle en minutes pour « {title} » (facultatif)",
    "list.doneAria": "Marquer « {title} » comme faite",
    "list.doneComplete": "« {title} » marquée comme faite{minutes}.",
    "list.minutesSuffix": " ({min} min)",
    "list.minutesError": "Durée réelle : un nombre entier de minutes entre {min} et {max}, ou laisser vide.",
    "list.dueNotTriggered": "Pas encore déclenchée",
    "list.dueNoDue": "Sans échéance",
    "list.dueDoneOn": "Terminée le {date}",
    "list.dueDone": "Terminée",
    "list.due": "Échéance : {date}",
    "list.detailAria": "Détail de « {title} »",

    "status.overdue": "En retard",
    "status.due_today": "Aujourd'hui",
    "status.upcoming": "Bientôt",
    "status.scheduled": "Planifiée",
    "status.unscheduled": "Sans échéance",
    "status.dormant": "En attente",
    "status.done": "Terminée",
    "filter.status.all": "Toutes sauf terminées",
    "filter.status.overdue": "En retard",
    "filter.status.due_today": "Aujourd'hui",
    "filter.status.upcoming": "Bientôt",
    "filter.status.scheduled": "Planifiées",
    "filter.status.unscheduled": "Sans échéance",
    "filter.status.dormant": "En attente de déclenchement",
    "filter.status.done": "Terminées",
    "sort.computed": "Ordre recommandé",
    "sort.due": "Par échéance",

    "recurrence.interval": "Périodique (tous les N jours)",
    "recurrence.once": "Une seule fois",
    "recurrence.triggered": "Sur déclenchement",
    "recurrence.weekly": "Jours fixes",
    "recurrence.daily": "Tous les jours",
    "recurrence.everyDays": "Tous les {days} jours",
    "recurrence.weekly.every": "Chaque {days} à {time}",
    "recurrence.weekly.everyOther": "Un {days} sur deux à {time}",
    "recurrence.weekly.everyN": "Un {days} toutes les {n} semaines à {time}",
    "recurrence.weekly.multiple": "{days} à {time}",
    "recurrence.weekly.multipleEvery": "{days}, une semaine sur {n} à {time}",

    "effort.low": "Faible",
    "effort.medium": "Moyen",
    "effort.high": "Élevé",

    "admin.trigger": "Déclencher",
    "admin.triggerAria": "Déclencher « {title} » maintenant",
    "admin.triggered": "« {title} » déclenchée : à faire aujourd'hui.",
    "admin.edit": "Modifier",
    "admin.editAria": "Modifier « {title} »",
    "admin.delete": "Supprimer",
    "admin.deleteAria": "Supprimer « {title} »",
    "admin.deleteConfirm": "Supprimer « {title} » et tout son historique ? Cette action est définitive.",
    "admin.deleted": "« {title} » supprimée.",

    "detail.description": "Description",
    "detail.recurrence": "Récurrence",
    "detail.triggerState": "État du déclencheur",
    "detail.due": "Échéance",
    "detail.notice": "Préavis",
    "detail.estimated": "Durée estimée",
    "detail.effort": "Effort",
    "detail.area": "Zone",
    "detail.assignees": "Responsables",
    "detail.risk": "Risque concret",
    "detail.lastDone": "Dernière réalisation",
    "detail.dayOne": "jour",
    "detail.dayMany": "jours",
    "detail.unassigned": "Non attribuée",
    "detail.never": "Jamais",
    "detail.yes": "Oui",
    "detail.no": "Non",
    "detail.dash": "—",
    "detail.history": "Historique",
    "detail.noHistory": "Aucune réalisation enregistrée.",
    "detail.by": "par {who}",
    "detail.declared": "(déclarée)",
    "detail.id": "Identifiant (automatisations)",
    "detail.idAria": "Identifiant de « {title} »",
    "detail.copy": "Copier",
    "detail.copyAria": "Copier l'identifiant de « {title} »",
    "detail.copied": "Identifiant copié.",
    "detail.copyFail": "Copie impossible : sélectionnez l'identifiant et copiez-le.",

    "rec.title": "Recommandations",
    "rec.why": "Pourquoi",
    "rec.steps": "Étapes",
    "rec.materials": "Matériel",
    "rec.precautions": "Précautions",

    "form.title": "Titre",
    "form.description": "Description",
    "form.area": "Zone",
    "form.recurrence": "Récurrence",
    "form.days": "Tous les … jours",
    "form.weekdays": "Jours",
    "form.weekdaysRequired": "Choisissez au moins un jour.",
    "form.everyWeeks": "Toutes les … semaines",
    "form.weekTime": "Heure",
    "form.weeksError": "Toutes les … semaines : un nombre entier entre 1 et 4.",
    "form.timeInvalid": "Heure invalide (format HH:MM).",
    "form.due": "Échéance",
    "form.dueRequired": "Obligatoire pour une tâche périodique.",
    "form.dueOptional": "Facultative.",
    "form.triggeredHint": "Une tâche sur déclenchement n'a pas d'échéance : elle devient à faire quand on la déclenche.",
    "trigger.title": "Déclencheur",
    "trigger.type": "Type de déclencheur",
    "trigger.none": "Aucun",
    "trigger.state": "État",
    "trigger.cycle_end": "Fin de cycle",
    "trigger.entity": "Entité",
    "trigger.entityPlaceholder": "domaine.objet",
    "trigger.to": "Valeur",
    "trigger.startAbove": "Puissance de démarrage (W)",
    "trigger.startFor": "Durée au-dessus (min)",
    "trigger.endBelow": "Puissance de fin (W)",
    "trigger.endFor": "Durée sous le seuil (min)",
    "trigger.endCount": "Passages sous le seuil avant la fin",
    "trigger.endCountHint": "1 à 10. Mettre 2 si la machine passe sous le seuil pendant le séchage.",
    "trigger.maxMinutes": "Durée maximale du cycle (min)",
    "trigger.maxMinutesHint": "0 à 1440, 0 = sans limite. Durée max : au-delà, la tâche est déclenchée même sans fin de cycle détectée.",
    "trigger.passes": "Passage {count}/{total}",
    "trigger.done": "Terminé",
    "trigger.doneMax": "Durée max atteinte",
    "trigger.donePasses": "{count}/{total} passages",
    "notify.title": "Notification",
    "notify.enabled": "Notifier quand la tâche est déclenchée",
    "notify.devices": "Téléphones",
    "notify.devicesHint": "Aucun coché : les téléphones des réglages de l'intégration.",
    "notify.noDevices": "Aucun téléphone avec l'application Home Assistant.",
    "notify.unknownDevice": "Appareil inconnu",
    "notify.heading": "Titre",
    "notify.headingHint": "Vide : le titre de la tâche.",
    "notify.message": "Message",
    "notify.messageHint": "Vide : un message court par défaut.",
    "notify.channel": "Channel Android",
    "notify.channelHint": "Vide : le channel des réglages.",
    "notify.homeOnly": "Seulement les téléphones à la maison",
    "notify.inherit": "Comme dans les réglages",
    "notify.yes": "Oui",
    "notify.no": "Non",
    "notify.reminder": "Rappeler si la tâche n'est pas faite",
    "form.tags": "Tags NFC",
    "tags.add": "Ajouter un tag…",
    "tags.help": "Choisissez un tag connu de Home Assistant ou scannez-en un : le prochain tag scanné dans les 60 s est ajouté à la tâche. Rien n'est enregistré avant Enregistrer.",
    "tags.scan": "Scanner pour lier",
    "tags.scanning": "Scan en cours… {s} s",
    "tags.cancel": "Annuler",
    "tags.added": "Tag « {name} » ajouté à la tâche.",
    "tags.none": "Aucun tag scanné.",
    "tags.retry": "Réessayer",
    "tags.unknown": "Tag inconnu",
    "tags.removeAria": "Retirer le tag {name}",
    "tags.badge": "NFC",
    "tags.badgeCount": "NFC ×{n}",
    "detail.tags": "Tags NFC",
    "trigger.hint": "Facultatif : la tâche se réveille toute seule quand l'entité reliée change.",
    "trigger.waiting": "En attente",
    "trigger.unavailable": "Entité indisponible",
    "trigger.cycleSince": "Cycle en cours depuis {time}",
    "trigger.lastFired": "Dernier déclenchement : {date}",
    "trigger.linked": "Relié à {name}",
    "trigger.entityRequired": "Choisissez une entité.",
    "trigger.entityInvalid": "Identifiant d'entité invalide (format domaine.objet).",
    "trigger.toRequired": "La valeur est obligatoire (1 à 64 caractères).",
    "trigger.boundsError": "Seuils invalides : puissance de 0 à 100 000 W, durées de 0 à 240 min, passages de 1 à 10, durée maximale de 0 à 1440 min, et la fin doit être sous le démarrage.",
    "form.notice": "Préavis (jours)",
    "form.noticeHint": "Fenêtre « Bientôt » avant l'échéance.",
    "form.estimated": "Durée estimée (min)",
    "form.effort": "Effort",
    "form.assignees": "Responsables (aucun = non attribuée)",
    "form.noUsers": "Aucun utilisateur disponible.",
    "form.usersUnavailable": "Liste des utilisateurs indisponible : les responsables ne seront pas modifiés.",
    "form.risk": "Risque concret si elle n'est pas faite (sécurité, dégâts)",
    "form.create": "Créer la tâche",
    "form.save": "Enregistrer",
    "form.cancel": "Annuler",
    "form.editTitle": "Modifier la tâche",
    "form.newTitle": "Nouvelle tâche",
    "form.lastDone": "Dernière fois faite",
    "form.lastDoneHint": "Facultative : ajoute une réalisation « déclarée » dans l'historique.",
    "form.titleRequired": "Le titre est obligatoire.",
    "form.recurrenceError": "Récurrence : un nombre entier de jours, au moins 1.",
    "form.dueInvalid": "Échéance invalide.",
    "form.dueRequiredInterval": "L'échéance est obligatoire pour une tâche périodique.",
    "form.noticeError": "Préavis : un nombre entier de jours, 0 ou plus.",
    "form.estimatedError": "Durée estimée : un nombre entier entre {min} et {max} minutes, ou vide.",
    "form.noChange": "Aucune modification.",
    "form.updated": "« {title} » mise à jour.",
    "form.created": "« {title} » créée.",
    "form.unknownArea": "Zone inconnue",
    "form.optional": "facultatif",

    "category.kitchen": "Cuisine",
    "category.bathroom": "Salle de bain",
    "category.floors": "Sols",
    "category.laundry": "Linge",
    "category.waste": "Déchets",
    "category.outdoor": "Extérieur",
    "category.equipment": "Équipement",
    "category.safety": "Sécurité",
    "category.pets": "Animaux",

    "catalog.search": "Titre du modèle",
    "catalog.category": "Catégorie",
    "catalog.allCategories": "Toutes les catégories",
    "catalog.loading": "Chargement du catalogue…",
    "catalog.noMatch": "Aucun modèle ne correspond à la recherche.",
    "catalog.empty": "Le catalogue est vide.",
    "catalog.active": "Actif ×{n}",
    "catalog.activate": "Activer",
    "catalog.selectMultiple": "Activer la sélection",
    "catalog.why": "Pourquoi",
    "catalog.steps": "Étapes",
    "catalog.materials": "Matériel",
    "catalog.precautions": "Précautions",
    "catalog.frequency": "Fréquence conseillée",
    "catalog.frequencyRange": "tous les {min} à {max} jours",
    "catalog.usageBasis": "Fréquence d'usage, pas de norme",
    "catalog.effort": "Effort",
    "catalog.duration": "Durée estimée",
    "catalog.risk": "Risque concret",
    "catalog.selectAria": "Sélectionner « {title} » pour une activation groupée",

    "activate.title": "Activer le modèle",
    "activate.area": "Zone",
    "activate.due": "Échéance",
    "activate.dueHint": "Laissée vide, la date est calculée automatiquement : dernière réalisation + fréquence, sinon maintenant pour un modèle à risque concret, sinon maintenant + fréquence.",
    "activate.lastDone": "Dernière fois faite",
    "activate.frequency": "Fréquence (jours)",
    "activate.frequencyHint": "Conseillé : tous les {min} à {max} jours.",
    "activate.titleLabel": "Titre",
    "activate.estimated": "Durée estimée (min)",
    "activate.assignees": "Responsables",
    "activate.areaHint": "Aucune case cochée : tâche sans zone.",
    "activate.alreadyActiveAreas": "Déjà actif dans {areas}.",
    "activate.createOne": "Créer une tâche",
    "activate.createMany": "Créer {n} tâches",
    "activate.tooMany": "{total} tâches, le maximum est {max} par activation.",
    "activate.success": "« {title} » activée.",
    "activate.failure": "Activation refusée : aucune tâche créée.",

    "group.title": "Activer {n} modèles",
    "group.headingModel": "Modèle",
    "group.headingArea": "Zone",
    "group.headingDue": "Échéance",
    "group.headingLastDone": "Dernière fois faite",
    "group.headingFrequency": "Fréquence",
    "group.frequencyRange": "{min}-{max} j",
    "group.success": "{n} tâches créées.",

    "proposal.banner": "La fréquence conseillée est passée à {recommended} jours (actuellement {current}).",
    "proposal.adopt": "Adopter",
    "proposal.ignore": "Ignorer",
    "proposal.adopted": "Fréquence mise à jour.",
    "proposal.ignored": "Proposition ignorée.",

    "notice.close": "Fermer",
    "notice.closeAria": "Fermer le message",

    "tab.members": "Membres",
    "members.title": "Membres du foyer",
    "members.active": "Membres actifs",
    "members.archived": "Archivés",
    "members.new": "Nouveau membre",
    "members.edit": "Modifier",
    "members.editAria": "Modifier « {name} »",
    "members.archive": "Archiver",
    "members.archiveAria": "Archiver « {name} »",
    "members.archiveConfirm": "Archiver « {name} » ? Son historique reste visible.",
    "members.name": "Prénom",
    "members.icon": "Icône",
    "members.color": "Couleur",
    "members.person": "Entité personne (facultatif)",
    "members.empty": "Aucun membre.",
    "members.nameRequired": "Le prénom est obligatoire.",
    "members.colorInvalid": "Couleur invalide (format #RRGGBB).",
    "members.created": "« {name} » créé.",
    "members.updated": "« {name} » mis à jour.",
    "members.archived": "« {name} » archivé.",
    "members.save": "Enregistrer",

    "done.dialogTitle": "Marquer comme faite",
    "done.member": "Membre",
    "done.memberDoneBy": "Fait par",
    "done.memberRequired": "Choisissez un membre.",
    "done.minutes": "Durée réelle (min)",
    "done.minutesOptional": "Facultatif.",
    "done.validate": "Valider",
    "done.close": "Fermer",

    "undo.button": "Annuler ({s} s)",
    "undo.aria": "Annuler la dernière action sur « {title} »",
    "undo.failed": "Annulation impossible.",
    "undo.success": "Action annulée.",
    "undo.banner.done": "« {title} » marquée faite",
    "undo.banner.postponed": "« {title} » reportée",

    "postpone.title": "Reporter « {title} »",
    "postpone.button": "Reporter",
    "postpone.aria": "Reporter « {title} »",
    "postpone.tomorrow": "Demain",
    "postpone.plusDays3": "+3 jours",
    "postpone.plusWeek": "+1 semaine",
    "postpone.date": "Date…",
    "postpone.dateHint": "Reprise au-delà de la prochaine occurrence peut être refusée.",
    "postpone.dateRequired": "Choisissez une date.",
    "postpone.dateInvalid": "Date invalide.",
    "postpone.done": "« {title} » reportée.",

    "form.icon": "Icône",
    "form.iconHint": "Laissée vide, l'icône est automatique (modèle, pièce, puis défaut).",
    "form.grace": "Au plus tard (jours après l'échéance)",
    "form.graceHint": "Reste « À faire » puis passe « En retard ».",
    "form.graceError": "Fourchette idéale : un entier entre {min} et {max}.",

    "detail.lateFrom": "En retard à partir du {date}",
    "detail.postponed": "Reportée du {from} au {to}",

    "status.due": "À faire",
    "filter.status.due": "À faire",

    "error.invalid_task": "Données refusées{detail}.",
    "error.unauthorized": "Action réservée aux administrateurs de Home Assistant.",
    "error.not_found": "Tâche introuvable : elle a peut-être été supprimée entre-temps.",
    "error.not_loaded": "L'intégration Household Maintenance n'est pas configurée.",
    "error.invalid_format": "Requête refusée par Home Assistant{detail}.",
    "error.default": "Impossible de joindre Home Assistant{detail}.",
  },
  en: {
    "app.title": "Maintenance",
    "tab.tasks": "Tasks",
    "tab.catalog": "Catalog",
    "tabs.aria": "Panel sections",

    "search.placeholder": "Task title",
    "search.label": "Search",
    "filter.status": "Status",
    "filter.area": "Area",
    "filter.sort": "Sort",
    "filters.aria": "Search and filters",
    "filter.allAreas": "All areas",
    "filter.noArea": "No area",
    "filter.newTask": "New task",
    "list.aria": "Tasks",
    "list.loading": "Loading…",
    "list.taskOne": "task",
    "list.taskMany": "tasks",
    "list.shownOne": "task shown",
    "list.shownMany": "tasks shown",
    "list.of": "of",
    "list.noMatch": "No task matches the search.",
    "list.noStatus": "No task with this status.",
    "list.noArea": "No area",
    "list.estimated": "≈ {min} min",
    "list.assignees": "Assignees: {names}",
    "list.details": "Details",
    "list.hideDetails": "Hide details",
    "list.risk": "Concrete risk",
    "list.done": "Done",
    "list.minutesPlaceholder": "min",
    "list.minutesAria": "Actual duration in minutes for “{title}” (optional)",
    "list.doneAria": "Mark “{title}” as done",
    "list.doneComplete": "“{title}” marked as done{minutes}.",
    "list.minutesSuffix": " ({min} min)",
    "list.minutesError": "Actual duration: a whole number of minutes between {min} and {max}, or leave empty.",
    "list.dueNotTriggered": "Not triggered yet",
    "list.dueNoDue": "No due date",
    "list.dueDoneOn": "Done on {date}",
    "list.dueDone": "Done",
    "list.due": "Due: {date}",
    "list.detailAria": "Detail of “{title}”",

    "status.overdue": "Overdue",
    "status.due_today": "Due today",
    "status.upcoming": "Upcoming",
    "status.scheduled": "Scheduled",
    "status.unscheduled": "No due date",
    "status.dormant": "Dormant",
    "status.done": "Done",
    "filter.status.all": "All but done",
    "filter.status.overdue": "Overdue",
    "filter.status.due_today": "Due today",
    "filter.status.upcoming": "Upcoming",
    "filter.status.scheduled": "Scheduled",
    "filter.status.unscheduled": "No due date",
    "filter.status.dormant": "Waiting to trigger",
    "filter.status.done": "Done",
    "sort.computed": "Recommended order",
    "sort.due": "By due date",

    "recurrence.interval": "Periodic (every N days)",
    "recurrence.once": "Once",
    "recurrence.triggered": "On trigger",
    "recurrence.weekly": "Fixed days",
    "recurrence.daily": "Every day",
    "recurrence.everyDays": "Every {days} days",
    "recurrence.weekly.every": "Every {days} at {time}",
    "recurrence.weekly.everyOther": "Every other {days} at {time}",
    "recurrence.weekly.everyN": "Every {n} weeks on {days} at {time}",
    "recurrence.weekly.multiple": "{days} at {time}",
    "recurrence.weekly.multipleEvery": "{days}, every {n} weeks at {time}",

    "effort.low": "Low",
    "effort.medium": "Medium",
    "effort.high": "High",

    "admin.trigger": "Trigger",
    "admin.triggerAria": "Trigger “{title}” now",
    "admin.triggered": "“{title}” triggered: due today.",
    "admin.edit": "Edit",
    "admin.editAria": "Edit “{title}”",
    "admin.delete": "Delete",
    "admin.deleteAria": "Delete “{title}”",
    "admin.deleteConfirm": "Delete “{title}” and all its history? This cannot be undone.",
    "admin.deleted": "“{title}” deleted.",

    "detail.description": "Description",
    "detail.recurrence": "Recurrence",
    "detail.triggerState": "Trigger state",
    "detail.due": "Due",
    "detail.notice": "Advance notice",
    "detail.estimated": "Estimated duration",
    "detail.effort": "Effort",
    "detail.area": "Area",
    "detail.assignees": "Assignees",
    "detail.risk": "Concrete risk",
    "detail.lastDone": "Last completion",
    "detail.dayOne": "day",
    "detail.dayMany": "days",
    "detail.unassigned": "Unassigned",
    "detail.never": "Never",
    "detail.yes": "Yes",
    "detail.no": "No",
    "detail.dash": "—",
    "detail.history": "History",
    "detail.noHistory": "No completion recorded.",
    "detail.by": "by {who}",
    "detail.declared": "(declared)",
    "detail.id": "Identifier (automations)",
    "detail.idAria": "Identifier of “{title}”",
    "detail.copy": "Copy",
    "detail.copyAria": "Copy the identifier of “{title}”",
    "detail.copied": "Identifier copied.",
    "detail.copyFail": "Copy failed: select the identifier and copy it.",

    "rec.title": "Recommendations",
    "rec.why": "Why",
    "rec.steps": "Steps",
    "rec.materials": "Materials",
    "rec.precautions": "Precautions",

    "form.title": "Title",
    "form.description": "Description",
    "form.area": "Area",
    "form.recurrence": "Recurrence",
    "form.days": "Every … days",
    "form.weekdays": "Days",
    "form.weekdaysRequired": "Choose at least one day.",
    "form.everyWeeks": "Every … weeks",
    "form.weekTime": "Time",
    "form.weeksError": "Every … weeks: a whole number between 1 and 4.",
    "form.timeInvalid": "Invalid time (HH:MM).",
    "form.due": "Due date",
    "form.dueRequired": "Required for a periodic task.",
    "form.dueOptional": "Optional.",
    "form.triggeredHint": "A triggered task has no due date: it becomes due when triggered.",
    "trigger.title": "Trigger",
    "trigger.type": "Trigger type",
    "trigger.none": "None",
    "trigger.state": "State",
    "trigger.cycle_end": "Cycle end",
    "trigger.entity": "Entity",
    "trigger.entityPlaceholder": "domain.object",
    "trigger.to": "Value",
    "trigger.startAbove": "Start power (W)",
    "trigger.startFor": "Time above (min)",
    "trigger.endBelow": "End power (W)",
    "trigger.endFor": "Time below (min)",
    "trigger.endCount": "Passes below the threshold before the end",
    "trigger.endCountHint": "1 to 10. Use 2 if the machine drops below the threshold while drying.",
    "trigger.maxMinutes": "Longest cycle (min)",
    "trigger.maxMinutesHint": "0 to 1440, 0 = no limit. Longest duration: beyond it the task is triggered even if no end of cycle was detected.",
    "trigger.passes": "Pass {count}/{total}",
    "trigger.done": "Finished",
    "trigger.doneMax": "Longest duration reached",
    "trigger.donePasses": "{count}/{total} passes",
    "notify.title": "Notification",
    "notify.enabled": "Notify when the task is triggered",
    "notify.devices": "Phones",
    "notify.devicesHint": "None ticked: the phones set in the integration options.",
    "notify.noDevices": "No phone with the Home Assistant app.",
    "notify.unknownDevice": "Unknown device",
    "notify.heading": "Title",
    "notify.headingHint": "Empty: the task title.",
    "notify.message": "Message",
    "notify.messageHint": "Empty: a short default message.",
    "notify.channel": "Android channel",
    "notify.channelHint": "Empty: the channel set in the options.",
    "notify.homeOnly": "Only phones that are at home",
    "notify.inherit": "As set in the options",
    "notify.yes": "Yes",
    "notify.no": "No",
    "notify.reminder": "Remind me if the task is not done",
    "form.tags": "NFC tags",
    "tags.add": "Add a tag…",
    "tags.help": "Pick a tag known to Home Assistant or scan one: the next tag scanned within 60 s is added to the task. Nothing is saved before Save.",
    "tags.scan": "Scan to link",
    "tags.scanning": "Scanning… {s} s",
    "tags.cancel": "Cancel",
    "tags.added": "Tag “{name}” added to the task.",
    "tags.none": "No tag scanned.",
    "tags.retry": "Retry",
    "tags.unknown": "Unknown tag",
    "tags.removeAria": "Remove tag {name}",
    "tags.badge": "NFC",
    "tags.badgeCount": "NFC ×{n}",
    "detail.tags": "NFC tags",
    "trigger.hint": "Optional: the task wakes up on its own when the linked entity changes.",
    "trigger.waiting": "Waiting",
    "trigger.unavailable": "Entity unavailable",
    "trigger.cycleSince": "Cycle running since {time}",
    "trigger.lastFired": "Last triggered: {date}",
    "trigger.linked": "Linked to {name}",
    "trigger.entityRequired": "Choose an entity.",
    "trigger.entityInvalid": "Invalid entity id (domain.object).",
    "trigger.toRequired": "The value is required (1 to 64 characters).",
    "trigger.boundsError": "Invalid thresholds: power 0 to 100,000 W, durations 0 to 240 min, 1 to 10 passes, longest cycle 0 to 1440 min, and the end must be below the start.",
    "form.notice": "Advance notice (days)",
    "form.noticeHint": "“Upcoming” window before the due date.",
    "form.estimated": "Estimated duration (min)",
    "form.effort": "Effort",
    "form.assignees": "Assignees (none = unassigned)",
    "form.noUsers": "No user available.",
    "form.usersUnavailable": "User list unavailable: assignees will not be changed.",
    "form.risk": "Concrete risk if not done (safety, damage)",
    "form.create": "Create task",
    "form.save": "Save",
    "form.cancel": "Cancel",
    "form.editTitle": "Edit task",
    "form.newTitle": "New task",
    "form.lastDone": "Last time done",
    "form.lastDoneHint": "Optional: adds a “declared” completion to the history.",
    "form.titleRequired": "The title is required.",
    "form.recurrenceError": "Recurrence: a whole number of days, at least 1.",
    "form.dueInvalid": "Invalid due date.",
    "form.dueRequiredInterval": "The due date is required for a periodic task.",
    "form.noticeError": "Advance notice: a whole number of days, 0 or more.",
    "form.estimatedError": "Estimated duration: a whole number between {min} and {max} minutes, or empty.",
    "form.noChange": "No changes.",
    "form.updated": "“{title}” updated.",
    "form.created": "“{title}” created.",
    "form.unknownArea": "Unknown area",
    "form.optional": "optional",

    "category.kitchen": "Kitchen",
    "category.bathroom": "Bathroom",
    "category.floors": "Floors",
    "category.laundry": "Laundry",
    "category.waste": "Waste",
    "category.outdoor": "Outdoor",
    "category.equipment": "Equipment",
    "category.safety": "Safety",
    "category.pets": "Pets",

    "catalog.search": "Template title",
    "catalog.category": "Category",
    "catalog.allCategories": "All categories",
    "catalog.loading": "Loading catalog…",
    "catalog.noMatch": "No template matches the search.",
    "catalog.empty": "The catalog is empty.",
    "catalog.active": "Active ×{n}",
    "catalog.activate": "Activate",
    "catalog.selectMultiple": "Activate selection",
    "catalog.why": "Why",
    "catalog.steps": "Steps",
    "catalog.materials": "Materials",
    "catalog.precautions": "Precautions",
    "catalog.frequency": "Recommended frequency",
    "catalog.frequencyRange": "every {min} to {max} days",
    "catalog.usageBasis": "Usage-based frequency, no standard",
    "catalog.effort": "Effort",
    "catalog.duration": "Estimated duration",
    "catalog.risk": "Concrete risk",
    "catalog.selectAria": "Select “{title}” for grouped activation",

    "activate.title": "Activate template",
    "activate.area": "Area",
    "activate.due": "Due date",
    "activate.dueHint": "Left empty, the date is computed automatically: last completion + frequency, otherwise now for a concrete-risk template, otherwise now + frequency.",
    "activate.lastDone": "Last time done",
    "activate.frequency": "Frequency (days)",
    "activate.frequencyHint": "Recommended: every {min} to {max} days.",
    "activate.titleLabel": "Title",
    "activate.estimated": "Estimated duration (min)",
    "activate.assignees": "Assignees",
    "activate.areaHint": "Check none to create the task without an area.",
    "activate.alreadyActiveAreas": "Already active in {areas}.",
    "activate.createOne": "Create one task",
    "activate.createMany": "Create {n} tasks",
    "activate.tooMany": "{total} tasks, the maximum is {max} per activation.",
    "activate.success": "“{title}” activated.",
    "activate.failure": "Activation refused: no task was created.",

    "group.title": "Activate {n} templates",
    "group.headingModel": "Template",
    "group.headingArea": "Area",
    "group.headingDue": "Due date",
    "group.headingLastDone": "Last time done",
    "group.headingFrequency": "Frequency",
    "group.frequencyRange": "{min}-{max} days",
    "group.success": "{n} tasks created.",

    "proposal.banner": "The recommended frequency is now {recommended} days (currently {current}).",
    "proposal.adopt": "Adopt",
    "proposal.ignore": "Ignore",
    "proposal.adopted": "Frequency updated.",
    "proposal.ignored": "Proposal dismissed.",

    "notice.close": "Close",
    "notice.closeAria": "Close message",

    "tab.members": "Members",
    "members.title": "Household members",
    "members.active": "Active members",
    "members.archived": "Archived",
    "members.new": "New member",
    "members.edit": "Edit",
    "members.editAria": "Edit “{name}”",
    "members.archive": "Archive",
    "members.archiveAria": "Archive “{name}”",
    "members.archiveConfirm": "Archive “{name}”? Their history stays visible.",
    "members.name": "First name",
    "members.icon": "Icon",
    "members.color": "Color",
    "members.person": "Person entity (optional)",
    "members.empty": "No member.",
    "members.nameRequired": "The first name is required.",
    "members.colorInvalid": "Invalid color (#RRGGBB).",
    "members.created": "“{name}” created.",
    "members.updated": "“{name}” updated.",
    "members.archived": "“{name}” archived.",
    "members.save": "Save",

    "done.dialogTitle": "Mark as done",
    "done.member": "Member",
    "done.memberDoneBy": "Done by",
    "done.memberRequired": "Choose a member.",
    "done.minutes": "Actual duration (min)",
    "done.minutesOptional": "Optional.",
    "done.validate": "Validate",
    "done.close": "Close",

    "undo.button": "Undo ({s} s)",
    "undo.aria": "Undo the last action on “{title}”",
    "undo.failed": "Undo failed.",
    "undo.success": "Action undone.",
    "undo.banner.done": "“{title}” marked done",
    "undo.banner.postponed": "“{title}” postponed",

    "postpone.title": "Postpone “{title}”",
    "postpone.button": "Postpone",
    "postpone.aria": "Postpone “{title}”",
    "postpone.tomorrow": "Tomorrow",
    "postpone.plusDays3": "+3 days",
    "postpone.plusWeek": "+1 week",
    "postpone.date": "Date…",
    "postpone.dateHint": "Postponing beyond the next occurrence may be refused.",
    "postpone.dateRequired": "Choose a date.",
    "postpone.dateInvalid": "Invalid date.",
    "postpone.done": "“{title}” postponed.",

    "form.icon": "Icon",
    "form.iconHint": "Left empty, the icon is automatic (template, area, then default).",
    "form.grace": "At the latest (days after the due date)",
    "form.graceHint": "Stays “To do” then becomes “Overdue”.",
    "form.graceError": "Ideal window: a whole number between {min} and {max}.",

    "detail.lateFrom": "Overdue from {date}",
    "detail.postponed": "Postponed from {from} to {to}",

    "status.due": "To do",
    "filter.status.due": "To do",

    "error.invalid_task": "Data rejected{detail}.",
    "error.unauthorized": "Reserved for Home Assistant administrators.",
    "error.not_found": "Task not found: it may have been deleted since.",
    "error.not_loaded": "The Household Maintenance integration is not configured.",
    "error.invalid_format": "Request rejected by Home Assistant{detail}.",
    "error.default": "Cannot reach Home Assistant{detail}.",
  },
};

// --------------------------------------------------------------------------
// Helpers
// --------------------------------------------------------------------------

function lang(hass) {
  const value = (hass && hass.locale && hass.locale.language) || (hass && hass.language) || "";
  return String(value).toLowerCase().startsWith("fr") ? "fr" : "en";
}

function tr(hass, key, params) {
  const dict = I18N[lang(hass)] || I18N.fr;
  let text = dict[key];
  if (text === undefined) text = key;
  if (params) {
    for (const [name, value] of Object.entries(params)) {
      text = text.split(`{${name}}`).join(String(value));
    }
  }
  return text;
}

function language(hass) {
  return (hass && hass.locale && hass.locale.language) || (hass && hass.language) || "fr";
}

function timeZone(hass) {
  const pref = hass && hass.locale && hass.locale.time_zone;
  return pref === "server" && hass.config && hass.config.time_zone ? hass.config.time_zone : undefined;
}

// ---- dates: follow the Home Assistant profile (hass.locale) ---------------
// date_format: language | system | DMY | MDY | YMD ; time_format: language |
// system | 12 | 24. Explicit orders are numeric dd/mm/yyyy style with "/".

function browserLocale() {
  return (typeof navigator !== "undefined" && navigator && navigator.language) || undefined;
}

function localeSetting(hass, key) {
  return (hass && hass.locale && hass.locale[key]) || "language";
}

function formatDatePart(hass, date, zone) {
  const setting = localeSetting(hass, "date_format");
  const numeric = { year: "numeric", month: "2-digit", day: "2-digit", timeZone: zone };
  try {
    const orders = { DMY: ["day", "month", "year"], MDY: ["month", "day", "year"], YMD: ["year", "month", "day"] };
    if (orders[setting]) {
      const parts = {};
      for (const part of new Intl.DateTimeFormat("en-US", numeric).formatToParts(date)) parts[part.type] = part.value;
      return orders[setting].map((type) => parts[type]).join("/");
    }
    return new Intl.DateTimeFormat(setting === "system" ? browserLocale() : language(hass), numeric).format(date);
  } catch (_) {
    return date.toLocaleDateString();
  }
}

function formatTimePart(hass, date, zone) {
  const setting = localeSetting(hass, "time_format");
  try {
    if (setting === "24") {
      return new Intl.DateTimeFormat("en-US", { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: zone }).format(date);
    }
    if (setting === "12") {
      return new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit", hour12: true, timeZone: zone }).format(date);
    }
    const locale = setting === "system" ? browserLocale() : language(hass);
    return new Intl.DateTimeFormat(locale, { hour: "numeric", minute: "2-digit", timeZone: zone }).format(date);
  } catch (_) {
    return date.toLocaleTimeString();
  }
}

// The only place that turns a timestamp into text for display.
function formatDate(hass, value, withTime = true) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  const zone = timeZone(hass);
  const day = formatDatePart(hass, date, zone);
  return withTime ? `${day} ${formatTimePart(hass, date, zone)}` : day;
}

function formatTime(hass, value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return formatTimePart(hass, date, timeZone(hass));
}

function formatNumber(hass, value) {
  try {
    return new Intl.NumberFormat(language(hass)).format(value);
  } catch (_) {
    return String(value);
  }
}

function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on") && typeof value === "function") el.addEventListener(key.slice(2), value);
    else if (key === "class") el.className = value;
    else if (key === "text") el.textContent = value;
    else if (key.includes("-") || !(key in el)) el.setAttribute(key, value === true ? "" : value);
    else el[key] = value;
  }
  for (const child of children.flat(Infinity)) {
    if (child !== null && child !== undefined && child !== false) el.append(child);
  }
  return el;
}

function memberInitial(name) {
  const trimmed = String(name || "").trim();
  return trimmed ? Array.from(trimmed)[0].toUpperCase() : "?";
}

function safePictureUrl(value) {
  if (typeof value !== "string") return null;
  if (/^https?:\/\//i.test(value) || value.startsWith("/")) return value;
  return null;
}

function memberAvatarNode(member, hass) {
  const avatar = h("div", { class: "member-tile-avatar" });
  let picture = null;
  if (member && member.person_entity_id && hass && hass.states) {
    const state = hass.states[member.person_entity_id];
    if (state && state.attributes) picture = safePictureUrl(state.attributes.entity_picture);
  }
  const fallback = () => {
    avatar.replaceChildren();
    if (member && member.color) avatar.setAttribute("style", `--member-color:${member.color}`);
    if (member && member.icon) avatar.append(h("ha-icon", { icon: member.icon }));
    else avatar.append(h("span", { class: "member-tile-initial", text: memberInitial(member && member.name) }));
  };
  if (picture) {
    const img = h("img", { class: "member-tile-img", src: picture, alt: "" });
    img.addEventListener("error", fallback);
    avatar.append(img);
  } else {
    fallback();
  }
  return avatar;
}

function labelled(id, text, control, hint, className = "field") {
  control.id = id;
  let hintEl = null;
  if (hint) {
    hintEl = typeof hint === "string" ? h("span", { class: "hint", text: hint }) : hint;
    hintEl.id = `${id}-hint`;
    control.setAttribute("aria-describedby", hintEl.id);
  }
  return h("div", { class: className }, h("label", { htmlFor: id, text }), control, hintEl);
}

function errorText(err, t) {
  const detail = err && err.message ? ` (${err.message})` : "";
  const code = err && err.code;
  const key = code && I18N.fr[`error.${code}`] ? `error.${code}` : "error.default";
  return t(key, { detail });
}

function toLocalInput(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  const pad = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function fromLocalInput(value) {
  if (!value) return null;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? undefined : date.toISOString();
}

function parseInteger(raw, min, max) {
  const text = String(raw === undefined || raw === null ? "" : raw).trim();
  if (!text) return { value: null };
  if (!/^\d+$/.test(text)) return { error: true };
  const value = Number(text);
  if (value < min || (max !== undefined && value > max)) return { error: true };
  return { value };
}

function fold(text) {
  return String(text || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLocaleLowerCase();
}

function plural(count, one, many) {
  return `${count} ${count > 1 ? many : one}`;
}

function weekdayName(hass, index, style = "long") {
  // 2024-01-01 was a Monday; index 0..6 maps Monday..Sunday.
  const date = new Date(2024, 0, 1 + index);
  try {
    return new Intl.DateTimeFormat(language(hass), { weekday: style }).format(date);
  } catch (_) {
    return String(index);
  }
}

function weekdaysText(hass, weekdays) {
  return namesList(hass, weekdays.map((day) => weekdayName(hass, day)));
}

function namesList(hass, names) {
  if (names.length === 1) return names[0];
  try {
    return new Intl.ListFormat(language(hass), { style: "long", type: "conjunction" }).format(names);
  } catch (_) {
    return names.join(", ");
  }
}

function recurrenceText(recurrence, t, hass) {
  if (!recurrence) return "";
  if (recurrence.type === "interval") {
    return recurrence.days === 1 ? t("recurrence.daily") : t("recurrence.everyDays", { days: recurrence.days });
  }
  if (recurrence.type === "weekly") {
    const weekdays = recurrence.weekdays || [];
    const days = weekdaysText(hass, weekdays);
    const time = recurrence.time || "08:00";
    const every = recurrence.every_weeks || 1;
    if (weekdays.length === 1) {
      if (every === 1) return t("recurrence.weekly.every", { days, time });
      if (every === 2) return t("recurrence.weekly.everyOther", { days, time });
      return t("recurrence.weekly.everyN", { days, n: every, time });
    }
    if (every === 1) return t("recurrence.weekly.multiple", { days, time });
    return t("recurrence.weekly.multipleEvery", { days, n: every, time });
  }
  if (recurrence.type === "once") return t("recurrence.once");
  if (recurrence.type === "triggered") return t("recurrence.triggered");
  return recurrence.type;
}

function entityName(hass, entityId) {
  const state = hass && hass.states && hass.states[entityId];
  const name = state && state.attributes && state.attributes.friendly_name;
  return name || entityId || "";
}

function triggerStateText(task, t, hass) {
  if (!task || !task.trigger) return "";
  const state = task.trigger_state || {};
  let text;
  if (state.unavailable) text = t("trigger.unavailable");
  else if (state.phase === "started" && state.since) text = t("trigger.cycleSince", { time: formatTime(hass, state.since) });
  else text = t("trigger.waiting");
  const total = task.trigger.end_count || 1;
  const last = state.last_cycle;
  if (!state.unavailable && state.phase !== "started" && last) {
    text = t(last.reason === "max_minutes" ? "trigger.doneMax" : "trigger.done");
    if (total > 1) text += ` – ${t("trigger.donePasses", { count: last.end_passes, total })}`;
  }
  const parts = [text];
  if (!state.unavailable && state.phase === "started" && total > 1) {
    parts.push(t("trigger.passes", { count: state.end_passes || 0, total }));
  }
  if (state.last_fired_at) parts.push(t("trigger.lastFired", { date: formatDate(hass, state.last_fired_at) }));
  return parts.join(" · ");
}

const STYLE = `
  :host {
    display: block;
    min-height: 100vh;
    background: var(--primary-background-color, #fafafa);
    color: var(--primary-text-color, #212121);
    font-family: var(--paper-font-body1_-_font-family, var(--ha-font-family-body, Roboto, system-ui, sans-serif));
    font-size: 15px;
    line-height: 1.45;
  }
  * { box-sizing: border-box; }
  [hidden] { display: none !important; }
  .topbar {
    display: flex; align-items: center; gap: 8px;
    min-height: 56px; padding: 0 12px;
    background: var(--app-header-background-color, var(--primary-color, #03a9f4));
    color: var(--app-header-text-color, var(--text-primary-color, #fff));
    position: sticky; top: 0; z-index: 2;
  }
  .topbar h1 { flex: 1; margin: 0; font-size: 20px; font-weight: 400; }
  .topbar button {
    background: transparent; color: inherit; border: 1px solid currentColor;
  }
  .tabs {
    display: flex; gap: 4px; padding: 0 12px; margin: 0;
    background: var(--card-background-color, #fff);
    border-bottom: 1px solid var(--divider-color, rgba(0, 0, 0, 0.12));
    position: sticky; top: 56px; z-index: 1;
  }
  .tabs button.tab {
    background: transparent; border: none; border-bottom: 3px solid transparent; border-radius: 0;
    min-height: 44px; padding: 0 16px; font-weight: 500; color: var(--secondary-text-color, #616161);
  }
  .tabs button.tab[aria-selected="true"] {
    color: var(--primary-text-color, #212121); border-bottom-color: var(--primary-color, #03a9f4); font-weight: 600;
  }
  main { max-width: 960px; margin: 0 auto; padding: 16px; }
  .filters {
    display: grid; gap: 12px;
    grid-template-columns: minmax(160px, 1.2fr) repeat(3, minmax(160px, 1fr));
    padding: 12px; border-radius: 12px;
    background: var(--card-background-color, #fff);
    border: 1px solid var(--divider-color, rgba(0, 0, 0, 0.12));
  }
  .field { display: flex; flex-direction: column; gap: 4px; font-size: 13px; color: var(--secondary-text-color, #616161); }
  input, select, textarea {
    font: inherit; font-size: 15px; color: var(--primary-text-color, #212121);
    background: var(--card-background-color, #fff);
    border: 1px solid var(--secondary-text-color, #616161);
    border-radius: 8px; padding: 8px 10px; min-height: 40px; width: 100%;
  }
  textarea { min-height: 72px; resize: vertical; }
  input[type="checkbox"] { width: 20px; height: 20px; min-height: 0; accent-color: var(--primary-color, #03a9f4); }
  button {
    font: inherit; font-size: 14px; font-weight: 500; cursor: pointer;
    min-height: 40px; padding: 6px 14px; border-radius: 8px;
    color: var(--primary-text-color, #212121); background: transparent;
    border: 1px solid var(--secondary-text-color, #616161);
  }
  button.primary {
    border: 2px solid var(--primary-color, #03a9f4);
    background: rgba(3, 169, 244, 0.16);
    background: color-mix(in srgb, var(--primary-color, #03a9f4) 18%, transparent);
    font-weight: 600;
  }
  button.danger { border: 2px solid var(--error-color, #db4437); }
  button[disabled] { opacity: 0.55; cursor: progress; }
  :focus-visible { outline: 3px solid var(--primary-color, #03a9f4); outline-offset: 2px; }
  .notice { margin: 12px 0 0; padding: 10px 12px; border-radius: 8px; display: flex; gap: 8px; align-items: center; }
  .notice:empty { display: none; }
  .notice.success { background: rgba(67, 160, 71, 0.14); border: 1px solid var(--success-color, #43a047); }
  .notice.error { background: rgba(219, 68, 55, 0.12); border: 1px solid var(--error-color, #43a047); border-color: var(--error-color, #db4437); }
  .notice span { flex: 1; }
  .notice button { min-height: 32px; padding: 2px 10px; }
  .summary { margin: 16px 2px 8px; color: var(--secondary-text-color, #616161); font-size: 14px; }
  ul.tasks { list-style: none; margin: 0; padding: 0; display: grid; gap: 10px; }
  li.task {
    padding: 12px 14px; border-radius: 12px;
    background: var(--card-background-color, #fff);
    border: 1px solid var(--divider-color, rgba(0, 0, 0, 0.12));
    border-left: 6px solid var(--status-color);
  }
  .task-head { display: flex; flex-wrap: wrap; gap: 6px 10px; align-items: center; }
  .task-head h2 { margin: 0; font-size: 17px; font-weight: 500; }
  .badge {
    display: inline-flex; align-items: center; gap: 6px;
    font-size: 12px; font-weight: 500; padding: 2px 9px; border-radius: 999px;
    border: 1px solid var(--status-color); color: var(--primary-text-color, #212121);
  }
  .badge::before { content: ""; width: 8px; height: 8px; border-radius: 50%; background: var(--status-color); }
  .badge.risk { --status-color: var(--error-color, #db4437); }
  .badge.active { --status-color: var(--success-color, #43a047); }
  .badge.category { --status-color: var(--disabled-text-color, #9e9e9e); }
  .badge.area { border-color: var(--divider-color, rgba(0, 0, 0, 0.12)); }
  .badge.area::before { display: none; }
  .badge.area ha-icon { --mdc-icon-size: 14px; color: var(--secondary-text-color, #616161); }
  .badge.area .area-name { max-width: 16ch; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .badge.area.no-area { color: var(--secondary-text-color, #616161); border-style: dashed; }
  .meta { margin: 6px 0 0; padding: 0; list-style: none; display: flex; flex-wrap: wrap; gap: 2px 14px; color: var(--secondary-text-color, #616161); font-size: 14px; }
  .actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-top: 10px; }
  .done-group { display: inline-flex; gap: 6px; align-items: center; }
  .done-group input { width: 92px; }
  .admin-actions { display: inline-flex; flex-wrap: wrap; gap: 8px; margin-left: auto; }
  .detail { margin-top: 12px; padding-top: 10px; border-top: 1px solid var(--divider-color, rgba(0, 0, 0, 0.12)); }
  .detail dl { display: grid; grid-template-columns: max-content 1fr; gap: 4px 14px; margin: 0; }
  .detail dt { color: var(--secondary-text-color, #616161); }
  .detail dd { margin: 0; white-space: pre-wrap; }
  .id-group { display: inline-flex; flex-wrap: wrap; gap: 6px; align-items: center; }
  .id-group input { width: auto; min-width: 0; flex: 1 1 18ch; font-family: var(--code-font-family, monospace); font-size: 13px; }
  .detail h3 { font-size: 15px; margin: 14px 0 6px; font-weight: 500; }
  .detail ol, .detail ul { margin: 0; padding-left: 20px; }
  .proposal-banner {
    margin-top: 10px; padding: 10px 12px; border-radius: 8px;
    border: 1px solid var(--warning-color, #ffa600);
    background: rgba(255, 166, 0, 0.12);
    display: flex; flex-wrap: wrap; gap: 8px; align-items: center;
  }
  .proposal-banner span { flex: 1; min-width: 200px; }
  .empty, .error-box { padding: 24px; text-align: center; border-radius: 12px; background: var(--card-background-color, #fff); }
  .error-box { border: 1px solid var(--error-color, #db4437); }
  [data-status="overdue"] { --status-color: var(--error-color, #db4437); }
  [data-status="due"] { --status-color: var(--warning-color, #ffa600); }
  [data-status="due_today"] { --status-color: #1565c0; }
  [data-status="upcoming"] { --status-color: var(--info-color, #039be5); }
  [data-status="scheduled"] { --status-color: var(--success-color, #43a047); }
  [data-status="unscheduled"], [data-status="dormant"], [data-status="done"] { --status-color: var(--disabled-text-color, #9e9e9e); }
  dialog {
    width: min(760px, calc(100vw - 24px)); max-height: calc(100vh - 24px);
    padding: 0; border: none; border-radius: 16px;
    background: var(--card-background-color, #fff); color: var(--primary-text-color, #212121);
    box-shadow: 0 8px 32px rgba(0, 0, 0, 0.35);
  }
  dialog::backdrop { background: rgba(0, 0, 0, 0.45); }
  form.task-form { display: grid; gap: 14px; padding: 20px; }
  form.task-form h2 { margin: 0; font-size: 20px; font-weight: 500; }
  .row { display: grid; gap: 12px; grid-template-columns: 1fr 1fr; }
  fieldset { border: 1px solid var(--divider-color, rgba(0, 0, 0, 0.12)); border-radius: 8px; margin: 0; padding: 10px 12px; }
  legend { padding: 0 4px; font-size: 13px; color: var(--secondary-text-color, #616161); }
  .check { display: flex; gap: 10px; align-items: center; min-height: 36px; }
  .area-checkboxes { display: flex; flex-wrap: wrap; gap: 4px 16px; align-items: flex-start; }
  .area-checkboxes .warning-inline { flex-basis: 100%; }
  .hint { margin: 0; font-size: 13px; color: var(--secondary-text-color, #616161); }
  .form-error { margin: 0; padding: 10px 12px; border-radius: 8px; border: 1px solid var(--error-color, #db4437); background: rgba(219, 68, 55, 0.12); }
  .form-error:empty { display: none; }
  .form-buttons { display: flex; justify-content: flex-end; gap: 8px; }
  .visually-hidden { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }

  /* Catalog */
  .catalog { display: flex; flex-direction: column; gap: 12px; }
  .catalog-filters { display: grid; gap: 12px; grid-template-columns: 1fr 1fr; padding: 12px; border-radius: 12px; background: var(--card-background-color, #fff); border: 1px solid var(--divider-color, rgba(0, 0, 0, 0.12)); }
  .catalog-toolbar { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
  ul.catalog-list { list-style: none; margin: 0; padding: 0; display: grid; gap: 12px; }
  li.template-card { padding: 14px; border-radius: 12px; background: var(--card-background-color, #fff); border: 1px solid var(--divider-color, rgba(0, 0, 0, 0.12)); }
  .template-head { display: flex; flex-wrap: wrap; gap: 6px 10px; align-items: center; }
  .template-head h2 { margin: 0; font-size: 18px; font-weight: 500; flex: 1; }
  .rec-block h3 { font-size: 15px; margin: 12px 0 4px; font-weight: 500; }
  .rec-block p, .rec-block li { font-size: 14px; }
  .precautions {
    margin-top: 8px; padding: 10px 12px; border-radius: 8px;
    border: 1px solid var(--warning-color, #ffa600); border-left: 6px solid var(--warning-color, #ffa600);
    background: rgba(255, 166, 0, 0.1);
  }
  .precautions h3 { margin: 0 0 4px; }
  .precautions ul { margin: 0; padding-left: 20px; }
  .tpl-actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-top: 10px; }
  .warning-inline { color: var(--warning-color, #b26a00); font-size: 13px; }
  .activate-table { width: 100%; border-collapse: collapse; font-size: 14px; table-layout: fixed; }
  .activate-table th, .activate-table td { padding: 8px 6px; text-align: left; vertical-align: top; border-bottom: 1px solid var(--divider-color, rgba(0, 0, 0, 0.12)); overflow: hidden; }
  .activate-table th { color: var(--secondary-text-color, #616161); font-weight: 500; }
  .activate-table input, .activate-table select { font-size: 14px; }
  .activate-table input[type="number"] { width: 80px; min-width: 0; }
  .activate-table .col-area { width: 155px; }
  .activate-table .col-due { width: 150px; }
  .activate-table .col-lastdone { width: 150px; }
  .activate-table .col-freq { width: 150px; }
  .activate-table .model-name { font-weight: 500; }
  .activate-table .freq-group { display: flex; flex-wrap: wrap; gap: 4px; align-items: center; }
  .activate-table .freq-range { white-space: nowrap; color: var(--secondary-text-color, #616161); font-size: 12px; }
  .activate-table .warning-inline { display: block; margin-top: 4px; }

  .task-icon { --mdc-icon-size: 24px; color: var(--secondary-text-color, #616161); flex: 0 0 auto; }
  .undo { color: var(--primary-text-color, #212121); border-color: var(--warning-color, #ffa600); }
  .undo-banner { margin: 8px 0 0; display: flex; flex-direction: column; gap: 6px; }
  .undo-banner:empty { display: none; }
  .undo-entry {
    display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px;
    padding: 8px 10px; border-radius: 8px;
    border: 1px solid var(--warning-color, #ffa600); background: rgba(255, 166, 0, 0.12);
  }
  .members-list { list-style: none; margin: 0; padding: 0; display: grid; gap: 8px; }
  li.member-row { padding: 10px 12px; border-radius: 10px; background: var(--card-background-color, #fff); border: 1px solid var(--divider-color, rgba(0, 0, 0, 0.12)); }
  .member-row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
  .member-row .name { flex: 1; font-weight: 500; }
  .member-archived { opacity: 0.6; }
  .member-tiles { display: flex; flex-wrap: wrap; gap: 8px; }
  .member-tile {
    display: flex; flex-direction: column; align-items: center; gap: 6px;
    min-width: 64px; min-height: 88px; padding: 10px 8px;
    border: 2px solid var(--divider-color, rgba(0, 0, 0, 0.12)); border-radius: 12px;
    cursor: pointer; background: var(--card-background-color, #fff);
    color: var(--primary-text-color, #212121);
  }
  .member-tile[aria-checked="true"] {
    border-color: var(--primary-color, #03a9f4);
    background: color-mix(in srgb, var(--primary-color, #03a9f4) 16%, transparent);
  }
  .member-tile-avatar {
    width: 44px; height: 44px; border-radius: 50%; flex: none;
    display: flex; align-items: center; justify-content: center; overflow: hidden;
    background: var(--member-color, var(--secondary-text-color, #616161));
    color: #fff;
  }
  .member-tile-avatar ha-icon { --mdc-icon-size: 24px; color: #fff; }
  .member-tile-img { width: 44px; height: 44px; border-radius: 50%; object-fit: cover; display: block; }
  .member-tile-initial { font-size: 20px; font-weight: 600; }
  .member-tile-name { max-width: 72px; font-size: 13px; line-height: 1.2; text-align: center; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

  .badge.nfc { border-color: var(--divider-color, rgba(0, 0, 0, 0.12)); }
  .badge.nfc::before { display: none; }
  .badge.nfc ha-icon { --mdc-icon-size: 14px; color: var(--secondary-text-color, #616161); }
  .tags-fields { display: grid; gap: 8px; }
  .tag-chips { display: flex; flex-wrap: wrap; gap: 6px; }
  .tag-chip {
    display: inline-flex; align-items: center; gap: 6px; padding: 2px 4px 2px 9px;
    border-radius: 999px; border: 1px solid var(--divider-color, rgba(0, 0, 0, 0.12));
    background: var(--card-background-color, #fff); font-size: 13px;
  }
  .tag-chip.highlight {
    border-color: var(--success-color, #43a047);
    background: rgba(67, 160, 71, 0.14);
  }
  .tag-chip ha-icon { --mdc-icon-size: 16px; color: var(--secondary-text-color, #616161); }
  .tag-chip .tag-remove {
    min-height: 24px; padding: 0 7px; border-radius: 999px; border: none;
    font-size: 16px; line-height: 1; color: var(--secondary-text-color, #616161);
  }
  .tag-add-row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
  .tag-add-row select { flex: 1 1 200px; width: auto; }
  .tag-scan-status { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin: 0; font-size: 13px; }
  .tag-scan-status:empty { display: none; }
  .tag-scan-status.success { color: var(--success-color, #43a047); }
  .tag-scan-status.error { color: var(--error-color, #db4437); }
  @media (max-width: 720px) {
    main { padding: 12px; }
    .filters, .catalog-filters { grid-template-columns: 1fr 1fr; }
    .filters .search { grid-column: 1 / -1; }
    .row { grid-template-columns: 1fr; }
    .admin-actions { margin-left: 0; }
    .activate-table th, .activate-table td { display: block; width: 100%; }
    .activate-table thead { display: none; }
    .activate-table tr { display: block; margin-bottom: 10px; }
    .activate-table td::before { content: attr(data-label); font-weight: 500; display: block; color: var(--secondary-text-color, #616161); font-size: 12px; }
    .activate-table select, .activate-table input[type="datetime-local"] { max-width: 100%; }
  }
`;

// --------------------------------------------------------------------------
// Panel
// --------------------------------------------------------------------------

class HouseholdMaintenancePanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._tasks = [];
    this._loaded = false;
    this._loadError = "";
    this._status = "all";
    this._sort = "computed";
    this._area = ALL_AREAS;
    this._query = "";
    this._expanded = new Set();
    this._minutes = new Map();
    this._users = null;
    this._seq = 0;
    this._started = false;
    this._tab = "tasks";
    this._catalog = [];
    this._catalogLoaded = false;
    this._catalogError = "";
    this._catalogCategory = "all";
    this._catalogQuery = "";
    this._catalogSelected = new Set();
    this._members = [];
    this._lastMemberId = null;
    this._tags = [];
    this._tagsLoaded = false;
    this._scanCleanup = null;
    this._undoTokens = new Map();
    this._undoTicker = null;
    this._t = (key, params) => tr(this._hass, key, params);
  }

  set hass(hass) {
    const previous = this._hass;
    const previousLang = previous ? lang(previous) : null;
    this._hass = hass;
    const currentLang = lang(hass);
    if (!this._list || previousLang !== currentLang) {
      this._renderShell();
      this._renderTab();
    }
    if (!previous || previous.areas !== hass.areas) this._renderAreaFilter();
    if (!previous || Boolean(previous.user && previous.user.is_admin) !== this._isAdmin()) {
      this._renderToolbar();
      this._renderTab();
      this._loadUsers();
      this._renderList();
    }
    if (!previous || previousLang !== currentLang) this._loadCatalog();
    if (this._menuButton) this._menuButton.hass = hass;
    if (this.isConnected) this._start();
  }

  get hass() {
    return this._hass;
  }

  set narrow(value) {
    this._narrow = value;
    if (this._menuButton) this._menuButton.narrow = value;
  }

  set panel(value) {
    this._panel = value;
  }

  connectedCallback() {
    if (this._hass) this._start();
  }

  disconnectedCallback() {
    this._stop();
  }

  _isAdmin() {
    return Boolean(this._hass && this._hass.user && this._hass.user.is_admin);
  }

  // ---- data -------------------------------------------------------------

  _start() {
    if (this._started) return;
    this._started = true;
    this._subscribe();
    this._refresh();
    this._loadCatalog();
    this._loadMembers();
    this._loadTags();
    this._timer = setInterval(() => this._refresh(), REFRESH_INTERVAL_MS);
  }

  _stop() {
    this._started = false;
    clearInterval(this._timer);
    clearTimeout(this._debounce);
    this._stopUndoTicker();
    const pending = this._unsubscribe;
    this._unsubscribe = null;
    if (pending) {
      pending.then((unsub) => Promise.resolve(unsub()).catch(() => {})).catch(() => {});
    }
  }

  _subscribe() {
    if (this._unsubscribe || !this._hass || !this._hass.connection) return;
    try {
      const pending = this._hass.connection.subscribeMessage(() => this._scheduleRefresh(), {
        type: "household_maintenance/subscribe",
      });
      this._unsubscribe = pending;
      pending.catch(() => {
        if (this._unsubscribe === pending) this._unsubscribe = null;
      });
    } catch (_) {
      this._unsubscribe = null;
    }
  }

  _scheduleRefresh(delay = 250) {
    clearTimeout(this._debounce);
    this._debounce = setTimeout(() => this._refresh(), delay);
  }

  async _refresh() {
    if (!this._hass) return;
    const seq = ++this._seq;
    try {
      const result = await this._hass.callWS({ type: "household_maintenance/list", status: this._status, sort: this._sort });
      if (seq !== this._seq) return;
      this._tasks = (result && result.tasks) || [];
      this._loadError = "";
    } catch (err) {
      if (seq !== this._seq) return;
      this._loadError = errorText(err, this._t);
    }
    this._loaded = true;
    this._renderList();
  }

  async _loadCatalog() {
    if (!this._hass) return;
    try {
      const result = await this._hass.callWS({
        type: "household_maintenance/catalog",
        language: this._hass.locale ? this._hass.locale.language : undefined,
      });
      this._catalog = (result && result.templates) || [];
      this._catalogError = "";
    } catch (err) {
      this._catalog = [];
      this._catalogError = errorText(err, this._t);
    }
    this._catalogLoaded = true;
    this._renderCatalogList();
    this._renderList();
  }

  async _loadUsers() {
    if (!this._isAdmin() || this._users || this._usersLoading) return;
    this._usersLoading = true;
    try {
      const users = await this._hass.callWS({ type: "config/auth/list" });
      this._users = (users || [])
        .filter((user) => user.is_active !== false && !user.system_generated)
        .sort((a, b) => String(a.name).localeCompare(String(b.name), lang(this._hass)));
      this._renderList();
    } catch (_) {
      this._users = null;
    } finally {
      this._usersLoading = false;
    }
  }

  async _loadMembers() {
    if (!this._hass) return;
    try {
      const result = await this._hass.callWS({ type: "household_maintenance/members" });
      this._members = (result && result.members) || [];
      this._lastMemberId = (result && result.last_member_id) || null;
    } catch (_) {
      this._members = [];
      this._lastMemberId = null;
    }
    this._renderMembers();
    this._renderList();
  }

  async _loadTags() {
    if (!this._hass) return;
    try {
      const result = await this._hass.callWS({ type: "household_maintenance/tags" });
      this._tags = (result && result.tags) || [];
    } catch (_) {
      this._tags = [];
    }
    this._tagsLoaded = true;
    if (this._tagRefresh) this._tagRefresh();
    this._renderList();
  }

  _activeMembers() {
    return this._members.filter((member) => !member.archived);
  }

  _memberName(memberId) {
    const member = this._members.find((m) => m.id === memberId);
    return member ? member.name : "";
  }

  _personEntityPicker(initial) {
    if (typeof customElements !== "undefined" && customElements.get("ha-selector")) {
      const selector = document.createElement("ha-selector");
      selector.selector = { entity: { domain: "person" } };
      selector.value = initial || "";
      if (this._hass) selector.hass = this._hass;
      selector.addEventListener("value-changed", (ev) => {
        selector.value = (ev.detail && ev.detail.value) || "";
      });
      return { element: selector, getValue: () => String(selector.value || "").trim() };
    }
    const input = h("input", { type: "text", value: initial || "", placeholder: "person.name" });
    return { element: input, getValue: () => input.value.trim() };
  }

  _renderMembers() {
    if (!this._membersList) return;
    const active = this._activeMembers();
    const archived = this._members.filter((member) => member.archived);

    const row = (member) => {
      const archivedBadge = member.archived ? h("span", { class: "badge category", text: this._t("members.archived") }) : null;
      const actions = h("span", { class: "admin-actions" });
      if (!member.archived) {
        actions.append(
          h("button", {
            type: "button",
            text: this._t("members.edit"),
            "aria-label": this._t("members.editAria", { name: member.name }),
            onclick: () => this._openMemberForm(member),
          }),
          h("button", {
            type: "button",
            class: "danger",
            text: this._t("members.archive"),
            "aria-label": this._t("members.archiveAria", { name: member.name }),
            onclick: async () => {
              if (!window.confirm(this._t("members.archiveConfirm", { name: member.name }))) return;
              const outcome = await this._call(
                { type: "household_maintenance/member_archive", member_id: member.id },
                this._t("members.archived", { name: member.name }),
              );
              if (outcome.ok) this._loadMembers();
              else this._showNotice(outcome.error, "error");
            },
          }),
        );
      }
      return h(
        "li",
        { class: `member-row${member.archived ? " member-archived" : ""}` },
        memberAvatarNode(member, this._hass),
        h("span", { class: "name", text: member.name }),
        archivedBadge,
        actions,
      );
    };

    // replaceChildren() writes the text "null" for a null argument (unlike h()),
    // so only real nodes are passed.
    const sections = [
      h(
        "div",
        { class: "catalog-toolbar" },
        h("button", { type: "button", class: "primary", text: this._t("members.new"), onclick: () => this._openMemberForm(null) }),
      ),
      h("h3", { text: this._t("members.active") }),
      active.length
        ? h("ul", { class: "members-list" }, active.map(row))
        : h("p", { class: "hint", text: this._t("members.empty") }),
    ];
    if (archived.length) sections.push(h("h3", { text: this._t("members.archived") }), h("ul", { class: "members-list" }, archived.map(row)));
    this._membersList.replaceChildren(...sections);
  }

  _openMemberForm(member) {
    if (!this._isAdmin()) return;
    const editing = Boolean(member);
    const m = member || {};
    const field = (label, control, hint) => labelled(`hm-m-${control.name || "x"}`, label, control, hint);

    const name = h("input", { name: "name", required: true, value: m.name || "", autocomplete: "off" });
    const icon = this._iconPicker(m.icon || "");
    const color = h("input", { name: "color", type: "text", value: m.color || "", placeholder: "#RRGGBB" });
    const person = this._personEntityPicker(m.person_entity_id || "");

    const error = h("p", { class: "form-error", role: "alert" });
    const submit = h("button", { type: "submit", class: "primary", text: this._t("members.save") });

    const form = h(
      "form",
      {
        class: "task-form",
        novalidate: true,
        onsubmit: async (ev) => {
          ev.preventDefault();
          error.textContent = "";
          const trimmed = name.value.trim();
          if (!trimmed) {
            error.textContent = this._t("members.nameRequired");
            return;
          }
          const colorValue = color.value.trim();
          if (colorValue && !/^#[0-9A-Fa-f]{6}$/.test(colorValue)) {
            error.textContent = this._t("members.colorInvalid");
            return;
          }
          const changes = { name: trimmed };
          if (icon.getValue()) changes.icon = icon.getValue();
          if (colorValue) changes.color = colorValue.toUpperCase();
          if (person.getValue()) changes.person_entity_id = person.getValue();
          let message;
          if (editing) {
            message = { type: "household_maintenance/member_update", member_id: m.id, changes };
          } else {
            message = { type: "household_maintenance/member_create", ...changes };
          }
          submit.disabled = true;
          const outcome = await this._call(
            message,
            this._t(editing ? "members.updated" : "members.created", { name: trimmed }),
          );
          submit.disabled = false;
          if (outcome.ok) {
            this._closeForm();
            this._loadMembers();
          } else error.textContent = outcome.error;
        },
      },
      h("h2", { id: "hm-form-title", text: editing ? this._t("members.edit") : this._t("members.new") }),
      field(this._t("members.name"), name),
      labelled("hm-m-icon", this._t("members.icon"), icon.element),
      field(this._t("members.color"), color),
      labelled("hm-m-person", this._t("members.person"), person.element),
      error,
      h(
        "div",
        { class: "form-buttons" },
        h("button", { type: "button", text: this._t("form.cancel"), onclick: () => this._closeForm() }),
        submit,
      ),
    );
    this._dialog.replaceChildren(form);
    if (typeof this._dialog.showModal === "function") this._dialog.showModal();
    else this._dialog.setAttribute("open", "");
    name.focus();
  }

  // ---- undo (60 s) -------------------------------------------------------

  _startUndo(taskId, token, title, kind) {
    const deadline = Date.now() + UNDO_TTL_MS;
    this._undoTokens.set(taskId, { token, deadline, title, kind });
    if (!this._undoTicker) {
      this._undoTicker = setInterval(() => this._tickUndo(), 1000);
    }
    this._renderUndoBanner();
    this._renderList();
  }

  _tickUndo() {
    const now = Date.now();
    for (const [taskId, entry] of this._undoTokens) {
      if (now >= entry.deadline) this._undoTokens.delete(taskId);
    }
    if (!this._undoTokens.size) this._stopUndoTicker();
    if (this.isConnected) {
      this._renderUndoBanner();
    }
  }

  _stopUndoTicker() {
    clearInterval(this._undoTicker);
    this._undoTicker = null;
  }

  _undoSecondsLeft(taskId) {
    const entry = this._undoTokens.get(taskId);
    if (!entry) return 0;
    return Math.max(0, Math.ceil((entry.deadline - Date.now()) / 1000));
  }

  _renderUndoBanner() {
    if (!this._undoBanner) return;
    const entries = [];
    for (const [taskId, entry] of this._undoTokens) {
      const kind = entry.kind === "postponed" ? "postponed" : "done";
      const button = h("button", {
        type: "button",
        class: "undo",
        text: this._t("undo.button", { s: this._undoSecondsLeft(taskId) }),
        "data-key": `undo:${taskId}`,
        "aria-label": this._t("undo.aria", { title: entry.title }),
        onclick: () => this._undo(taskId),
      });
      entries.push(
        h(
          "div",
          { class: "undo-entry" },
          h("span", { text: this._t(`undo.banner.${kind}`, { title: entry.title }) }),
          button,
        ),
      );
    }
    this._undoBanner.replaceChildren(...entries);
  }

  async _undo(taskId) {
    const entry = this._undoTokens.get(taskId);
    if (!entry) return;
    this._undoTokens.delete(taskId);
    if (!this._undoTokens.size) this._stopUndoTicker();
    const outcome = await this._call(
      { type: "household_maintenance/undo", undo_token: entry.token },
      this._t("undo.success"),
    );
    if (!outcome.ok) this._showNotice(this._t("undo.failed"), "error");
    this._renderUndoBanner();
    this._renderList();
  }

  async _call(message, successText) {
    try {
      const result = await this._hass.callWS(message);
      if (successText) this._showNotice(successText, "success");
      this._scheduleRefresh(0);
      return { ok: true, result };
    } catch (err) {
      return { ok: false, error: errorText(err, this._t) };
    }
  }

  _areas() {
    const areas = (this._hass && this._hass.areas) || {};
    return Object.values(areas)
      .map((area) => ({ id: area.area_id, name: area.name || area.area_id }))
      .sort((a, b) => a.name.localeCompare(b.name, lang(this._hass)));
  }

  _areaName(areaId) {
    if (!areaId) return "";
    const area = this._hass && this._hass.areas && this._hass.areas[areaId];
    return area ? area.name || areaId : "";
  }

  _tagName(tagId) {
    const tag = (this._tags || []).find((item) => item.id === tagId);
    return tag ? tag.name : this._t("tags.unknown");
  }

  _areaIcon(areaId) {
    const area = areaId && this._hass && this._hass.areas && this._hass.areas[areaId];
    return area && area.icon ? area.icon : "mdi:home-outline";
  }

  _userNames() {
    const names = new Map();
    const states = (this._hass && this._hass.states) || {};
    for (const [entityId, state] of Object.entries(states)) {
      const attrs = state && state.attributes;
      if (entityId.startsWith("person.") && attrs && attrs.user_id) {
        names.set(attrs.user_id, attrs.friendly_name || entityId);
      }
    }
    for (const user of this._users || []) if (user.name) names.set(user.id, user.name);
    const me = this._hass && this._hass.user;
    if (me && me.id && me.name) names.set(me.id, me.name);
    return names;
  }

  _visibleTasks() {
    const query = fold(this._query.trim());
    return this._tasks.filter((task) => {
      if (this._area === NO_AREA && task.area_id) return false;
      if (this._area !== ALL_AREAS && this._area !== NO_AREA && task.area_id !== this._area) return false;
      return !query || fold(task.title).includes(query);
    });
  }

  _templateById(id) {
    return this._catalog.find((template) => template.id === id);
  }

  // ---- tabs --------------------------------------------------------------

  _setTab(tab) {
    if ((tab === "catalog" || tab === "members") && !this._isAdmin()) return;
    this._tab = tab;
    if (tab === "members") this._loadMembers();
    this._renderTab();
  }

  _renderTab() {
    if (!this._tabBar) return;
    this._tabTasks.setAttribute("aria-selected", this._tab === "tasks" ? "true" : "false");
    this._tabCatalog.hidden = !this._isAdmin();
    this._tabCatalog.setAttribute("aria-selected", this._tab === "catalog" ? "true" : "false");
    this._tabMembers.hidden = !this._isAdmin();
    this._tabMembers.setAttribute("aria-selected", this._tab === "members" ? "true" : "false");
    if (!this._isAdmin() && this._tab !== "tasks") this._tab = "tasks";
    this._tasksSection.hidden = this._tab !== "tasks";
    this._catalogSection.hidden = this._tab !== "catalog";
    this._membersSection.hidden = this._tab !== "members";
    if (this._tab === "catalog") this._renderCatalogList();
    else if (this._tab === "members") this._renderMembers();
    else this._renderList();
  }

  // ---- rendering -----------------------------------------------------------

  _renderShell() {
    this._menuButton = document.createElement("ha-menu-button");
    this._menuButton.narrow = this._narrow;
    this._toolbarActions = h("div", { class: "toolbar-actions" });
    this._search = h("input", {
      type: "search",
      placeholder: this._t("search.placeholder"),
      oninput: (ev) => {
        this._query = ev.target.value;
        this._renderList();
      },
    });
    this._statusSelect = h(
      "select",
      {
        onchange: (ev) => {
          this._status = ev.target.value;
          this._refresh();
        },
      },
      STATUS_VALUES.map((value) => h("option", { value, text: this._t(`filter.status.${value}`), selected: value === this._status })),
    );
    this._areaSelect = h("select", {
      onchange: (ev) => {
        this._area = ev.target.value;
        this._renderList();
      },
    });
    this._sortSelect = h(
      "select",
      {
        onchange: (ev) => {
          this._sort = ev.target.value;
          this._refresh();
        },
      },
      SORT_VALUES.map((value) => h("option", { value, text: this._t(`sort.${value}`), selected: value === this._sort })),
    );
    this._notice = h("div", { class: "notice", role: "status", "aria-live": "polite" });
    this._undoBanner = h("div", { class: "undo-banner", role: "status", "aria-live": "polite" });
    this._summary = h("p", { class: "summary", "aria-live": "polite" });
    this._list = h("ul", { class: "tasks", "aria-label": this._t("list.aria") });
    this._dialog = h("dialog", { "aria-labelledby": "hm-form-title" });
    this._dialog.addEventListener("close", () => this._dialog.replaceChildren());

    this._tabTasks = h("button", { class: "tab", role: "tab", type: "button", text: this._t("tab.tasks"), onclick: () => this._setTab("tasks") });
    this._tabCatalog = h("button", { class: "tab", role: "tab", type: "button", text: this._t("tab.catalog"), onclick: () => this._setTab("catalog") });
    this._tabMembers = h("button", { class: "tab", role: "tab", type: "button", text: this._t("tab.members"), onclick: () => this._setTab("members") });
    this._tabBar = h("nav", { class: "tabs", role: "tablist", "aria-label": this._t("tabs.aria") }, this._tabTasks, this._tabCatalog, this._tabMembers);

    // Catalog controls (admin only section).
    this._catalogSearch = h("input", {
      type: "search",
      placeholder: this._t("catalog.search"),
      oninput: (ev) => {
        this._catalogQuery = ev.target.value;
        this._renderCatalogList();
      },
    });
    this._catalogCategorySelect = h(
      "select",
      {
        onchange: (ev) => {
          this._catalogCategory = ev.target.value;
          this._renderCatalogList();
        },
      },
      h("option", { value: "all", text: this._t("catalog.allCategories"), selected: this._catalogCategory === "all" }),
      CATEGORY_VALUES.map((value) => h("option", { value, text: this._t(`category.${value}`), selected: value === this._catalogCategory })),
    );
    this._catalogSelectBtn = h("button", { type: "button", class: "primary", text: this._t("catalog.selectMultiple"), onclick: () => this._openGroupActivation() });
    this._catalogList = h("ul", { class: "catalog-list" });

    this._tasksSection = h(
      "section",
      {},
      h(
        "section",
        { class: "filters", "aria-label": this._t("filters.aria") },
        labelled("hm-search", this._t("search.label"), this._search, null, "field search"),
        labelled("hm-status", this._t("filter.status"), this._statusSelect),
        labelled("hm-area", this._t("filter.area"), this._areaSelect),
        labelled("hm-sort", this._t("filter.sort"), this._sortSelect),
      ),
      this._notice,
      this._undoBanner,
      this._summary,
      this._list,
    );
    this._catalogSection = h(
      "section",
      { class: "catalog" },
      h(
        "section",
        { class: "catalog-filters" },
        labelled("hm-cat-search", this._t("search.label"), this._catalogSearch, null, "field search"),
        labelled("hm-cat-category", this._t("catalog.category"), this._catalogCategorySelect),
      ),
      h("div", { class: "catalog-toolbar" }, this._catalogSelectBtn),
      this._catalogList,
    );
    this._membersList = h("div", { class: "catalog" });
    this._membersSection = h("section", { class: "catalog" }, this._membersList);

    this.shadowRoot.replaceChildren(
      h("style", { text: STYLE }),
      h("header", { class: "topbar" }, this._menuButton, h("h1", { text: this._t("app.title") }), this._toolbarActions),
      this._tabBar,
      h("main", {}, this._tasksSection, this._catalogSection, this._membersSection),
      this._dialog,
    );
    this._renderAreaFilter();
    this._renderToolbar();
    this._renderUndoBanner();
  }

  _renderToolbar() {
    this._toolbarActions.replaceChildren();
    if (this._isAdmin()) {
      this._toolbarActions.append(
        h("button", { type: "button", text: this._t("filter.newTask"), onclick: () => this._openForm(null) }),
      );
    }
  }

  _renderAreaFilter() {
    if (!this._areaSelect) return;
    const areas = this._areas();
    if (this._area !== ALL_AREAS && this._area !== NO_AREA && !areas.some((a) => a.id === this._area)) {
      this._area = ALL_AREAS;
    }
    this._areaSelect.replaceChildren(
      h("option", { value: ALL_AREAS, text: this._t("filter.allAreas"), selected: this._area === ALL_AREAS }),
      h("option", { value: NO_AREA, text: this._t("filter.noArea"), selected: this._area === NO_AREA }),
      ...areas.map((area) => h("option", { value: area.id, text: area.name, selected: this._area === area.id })),
    );
    this._renderList();
  }

  _showNotice(text, kind) {
    clearTimeout(this._noticeTimer);
    this._notice.className = `notice ${kind}`;
    this._notice.replaceChildren(
      h("span", { text }),
      h("button", { type: "button", text: this._t("notice.close"), "aria-label": this._t("notice.closeAria"), onclick: () => this._notice.replaceChildren() }),
    );
    if (kind === "success") this._noticeTimer = setTimeout(() => this._notice.replaceChildren(), 6000);
  }

  _renderList() {
    if (!this._list || !this._hass) return;
    const active = this.shadowRoot.activeElement;
    const focusKey = active && active.dataset ? active.dataset.key : null;
    const names = this._userNames();
    const visible = this._visibleTasks();

    if (!this._loaded) {
      this._summary.textContent = this._t("list.loading");
      this._list.replaceChildren();
      return;
    }
    if (this._loadError) {
      this._summary.textContent = "";
      this._list.replaceChildren(h("li", { class: "error-box", role: "alert", text: this._loadError }));
      return;
    }
    const filtered = visible.length !== this._tasks.length;
    const shownWord = plural(visible.length, this._t("list.shownOne"), this._t("list.shownMany"));
    const allWord = plural(visible.length, this._t("list.taskOne"), this._t("list.taskMany"));
    this._summary.textContent = filtered
      ? `${shownWord} ${this._t("list.of")} ${formatNumber(this._hass, this._tasks.length)}`
      : allWord;
    if (!visible.length) {
      this._list.replaceChildren(
        h("li", { class: "empty", text: this._tasks.length ? this._t("list.noMatch") : this._t("list.noStatus") }),
      );
      return;
    }
    this._list.replaceChildren(...visible.map((task) => this._taskItem(task, names)));
    if (focusKey) {
      const target = this.shadowRoot.querySelector(`[data-key="${CSS.escape(focusKey)}"]`);
      if (target) target.focus();
    }
  }

  _dueText(task) {
    switch (task.status) {
      case "dormant":
        return this._t("list.dueNotTriggered");
      case "unscheduled":
        return this._t("list.dueNoDue");
      case "done":
        return task.done_at ? this._t("list.dueDoneOn", { date: formatDate(this._hass, task.done_at) }) : this._t("list.dueDone");
      default:
        return task.due_at ? this._t("list.due", { date: formatDate(this._hass, task.due_at) }) : this._t("list.dueNoDue");
    }
  }

  _assigneeNames(task, names) {
    return (task.assignees || []).map((id) => names.get(id)).filter(Boolean);
  }

  _proposalBanner(task) {
    if (!this._isAdmin() || !task.frequency_proposal) return null;
    const proposal = task.frequency_proposal;
    const current = task.recurrence && task.recurrence.days;
    const answer = async (accept) => {
      const outcome = await this._call(
        { type: "household_maintenance/frequency_proposal", task_id: task.id, accept },
        this._t(accept ? "proposal.adopted" : "proposal.ignored"),
      );
      if (!outcome.ok) this._showNotice(outcome.error, "error");
    };
    return h(
      "div",
      { class: "proposal-banner", role: "status" },
      h("span", { text: this._t("proposal.banner", { recommended: proposal.recommended_days, current }) }),
      h("button", { type: "button", class: "primary", text: this._t("proposal.adopt"), onclick: () => answer(true) }),
      h("button", { type: "button", text: this._t("proposal.ignore"), onclick: () => answer(false) }),
    );
  }

  _postponable(task) {
    return Boolean(task.due_at) && task.status !== "done";
  }

  _taskItem(task, names) {
    const id = task.id;
    const detailId = `hm-detail-${id}`;
    const expanded = this._expanded.has(id);
    const area = this._areaName(task.area_id);
    const assignees = this._assigneeNames(task, names);
    const hasArea = Boolean(area);
    const areaLabel = hasArea ? area : this._t("list.noArea");
    const areaBadge = h(
      "span",
      { class: hasArea ? "badge area" : "badge area no-area" },
      hasArea ? h("ha-icon", { icon: this._areaIcon(task.area_id) }) : null,
      h("span", { class: "area-name", text: areaLabel, title: areaLabel }),
    );
    const taskTags = task.tags || [];
    const nfcBadge = taskTags.length
      ? h(
          "span",
          { class: "badge nfc", title: taskTags.map((id) => this._tagName(id)).join(", ") },
          h("ha-icon", { icon: "mdi:nfc-variant" }),
          h("span", { text: taskTags.length > 1 ? this._t("tags.badgeCount", { n: taskTags.length }) : this._t("tags.badge") }),
        )
      : null;

    const late = task.grace_days > 0 && task.status === "due" && task.late_at
      ? this._t("detail.lateFrom", { date: formatDate(this._hass, task.late_at) })
      : null;

    const meta = h(
      "ul",
      { class: "meta" },
      h("li", { text: this._dueText(task) }),
      late ? h("li", { text: late }) : null,
      h("li", { text: recurrenceText(task.recurrence, this._t, this._hass) }),
      task.estimated_minutes ? h("li", { text: this._t("list.estimated", { min: task.estimated_minutes }) }) : null,
      assignees.length ? h("li", { text: this._t("list.assignees", { names: assignees.join(", ") }) }) : null,
      task.trigger ? h("li", { text: this._t("trigger.linked", { name: entityName(this._hass, task.trigger.entity_id) }) }) : null,
      task.trigger ? h("li", { text: triggerStateText(task, this._t, this._hass) }) : null,
    );

    const actions = h("div", { class: "actions" });
    if (task.status !== "done") actions.append(this._doneButton(task));
    if (this._postponable(task)) actions.append(this._postponeButton(task));
    actions.append(
      h("button", {
        type: "button",
        text: expanded ? this._t("list.hideDetails") : this._t("list.details"),
        "aria-expanded": String(expanded),
        "aria-controls": detailId,
        "data-key": `detail:${id}`,
        onclick: () => {
          if (this._expanded.has(id)) this._expanded.delete(id);
          else this._expanded.add(id);
          this._renderList();
        },
      }),
    );
    if (this._isAdmin()) actions.append(this._adminActions(task));

    return h(
      "li",
      { class: "task", "data-status": task.status },
      h(
        "div",
        { class: "task-head" },
        task.display_icon ? h("ha-icon", { class: "task-icon", icon: task.display_icon }) : null,
        h("h2", { text: task.title }),
        h("span", { class: "badge", "data-status": task.status, text: this._t(`status.${task.status}`) || task.status }),
        areaBadge,
        nfcBadge,
        task.concrete_risk ? h("span", { class: "badge risk", text: this._t("list.risk") }) : null,
      ),
      meta,
      this._proposalBanner(task),
      actions,
      expanded ? this._detail(task, names, detailId) : null,
    );
  }

  _doneButton(task) {
    const button = h("button", {
      type: "button",
      class: "primary",
      text: this._t("list.done"),
      "data-key": `done:${task.id}`,
      "aria-label": this._t("list.doneAria", { title: task.title }),
      onclick: () => this._openDoneDialog(task),
    });
    return h("span", { class: "done-group" }, button);
  }

  _postponeButton(task) {
    const button = h("button", {
      type: "button",
      text: this._t("postpone.button"),
      "data-key": `postpone:${task.id}`,
      "aria-label": this._t("postpone.aria", { title: task.title }),
      onclick: () => this._openPostponeDialog(task),
    });
    return h("span", {}, button);
  }

  _shortcutUntil(task, days) {
    const base = task.due_at ? new Date(task.due_at) : new Date();
    const now = new Date();
    return new Date(now.getFullYear(), now.getMonth(), now.getDate() + days, base.getHours(), base.getMinutes(), 0, 0);
  }

  _openPostponeDialog(task) {
    this._loadMembers();
    const activeCount = this._activeMembers().length;
    const member = this._memberSelect("postpone", this._lastMemberId);
    const date = h("input", { type: "datetime-local", name: "until" });
    const error = h("p", { class: "form-error", role: "alert" });
    const submit = h("button", { type: "button", class: "primary", text: this._t("done.validate") });
    const refresh = () => {
      submit.disabled = activeCount > 0 && !member.getValue();
    };
    if (member.element) member.element.addEventListener("change", refresh);
    refresh();

    const send = async (until) => {
      const message = { type: "household_maintenance/postpone", task_id: task.id, until };
      const memberId = member.getValue();
      if (memberId) message.member_id = memberId;
      submit.disabled = true;
      const outcome = await this._call(message, this._t("postpone.done", { title: task.title }));
      if (outcome.ok) {
        this._closeForm();
        if (outcome.result && outcome.result.undo_token) this._startUndo(task.id, outcome.result.undo_token, task.title, "postponed");
      } else {
        submit.disabled = false;
        error.textContent = outcome.error;
      }
    };
    submit.onclick = async () => {
      const value = fromLocalInput(date.value);
      if (value === undefined) {
        error.textContent = this._t("postpone.dateInvalid");
        return;
      }
      if (!value) {
        error.textContent = this._t("postpone.dateRequired");
        return;
      }
      await send(value);
    };

    const shortcut = (days, label) =>
      h("button", { type: "button", text: label, onclick: () => send(this._shortcutUntil(task, days).toISOString()) });

    const body = h(
      "form",
      { class: "task-form", novalidate: true, onsubmit: (ev) => { ev.preventDefault(); submit.click(); } },
      h("h2", { id: "hm-form-title", text: this._t("postpone.title", { title: task.title }) }),
      member.element ? h("div", {}, h("label", { text: this._t("done.member") }), member.element) : null,
      h(
        "div",
        { class: "done-group" },
        shortcut(POSTPONE_DAYS.tomorrow, this._t("postpone.tomorrow")),
        shortcut(POSTPONE_DAYS.three_days, this._t("postpone.plusDays3")),
        shortcut(POSTPONE_DAYS.one_week, this._t("postpone.plusWeek")),
      ),
      h("div", {}, h("label", { text: this._t("postpone.date") }), date, h("span", { class: "hint", text: this._t("postpone.dateHint") })),
      error,
      h(
        "div",
        { class: "form-buttons" },
        h("button", { type: "button", text: this._t("done.close"), onclick: () => this._closeForm() }),
        submit,
      ),
    );
    this._dialog.replaceChildren(body);
    if (typeof this._dialog.showModal === "function") this._dialog.showModal();
    else this._dialog.setAttribute("open", "");
    submit.focus();
  }

  _memberSelect(prefix, selectedId) {
    const active = this._activeMembers();
    if (!active.length) return { element: null, activeCount: 0, getValue: () => null };
    const preselected = selectedId && active.some((m) => m.id === selectedId) ? selectedId : "";
    let selected = preselected;
    let focusedIndex = 0;
    const group = h("div", { class: "member-tiles", role: "radiogroup", "aria-label": this._t("done.memberDoneBy") });
    const tiles = active.map((member) => ({
      id: member.id,
      node: h(
        "div",
        {
          class: "member-tile",
          role: "radio",
          onclick: () => choose(member.id),
          onkeydown: (ev) => keydown(member.id, ev),
        },
        memberAvatarNode(member, this._hass),
        h("span", { class: "member-tile-name", text: member.name }),
      ),
    }));
    for (const tile of tiles) group.append(tile.node);
    if (selected) {
      const index = tiles.findIndex((tile) => tile.id === selected);
      if (index >= 0) focusedIndex = index;
    }
    const paint = () => {
      tiles.forEach((tile, index) => {
        tile.node.setAttribute("aria-checked", String(tile.id === selected));
        tile.node.tabIndex = index === focusedIndex ? 0 : -1;
      });
    };
    const choose = (id) => {
      selected = id;
      const index = tiles.findIndex((tile) => tile.id === id);
      if (index >= 0) focusedIndex = index;
      paint();
      group.dispatchEvent(new CustomEvent("change"));
    };
    const keydown = (id, ev) => {
      const index = tiles.findIndex((tile) => tile.id === id);
      const key = ev.key;
      if (key === "ArrowRight" || key === "ArrowDown") {
        ev.preventDefault();
        focusedIndex = (index + 1) % tiles.length;
        paint();
        tiles[focusedIndex].node.focus();
      } else if (key === "ArrowLeft" || key === "ArrowUp") {
        ev.preventDefault();
        focusedIndex = (index - 1 + tiles.length) % tiles.length;
        paint();
        tiles[focusedIndex].node.focus();
      } else if (key === " " || key === "Enter") {
        ev.preventDefault();
        choose(id);
      }
    };
    paint();
    return { element: group, activeCount: active.length, getValue: () => selected || null };
  }

  _openDoneDialog(task) {
    this._loadMembers();
    const activeCount = this._activeMembers().length;
    const member = this._memberSelect("done", this._lastMemberId);
    const minutes = h("input", {
      type: "number",
      inputMode: "numeric",
      min: String(ACTUAL_MINUTES[0]),
      max: String(ACTUAL_MINUTES[1]),
      step: "1",
      placeholder: this._t("done.minutesOptional"),
      value: this._minutes.get(task.id) || "",
      oninput: (ev) => this._minutes.set(task.id, ev.target.value),
    });
    const shortcuts = h(
      "span",
      { class: "done-group" },
      MINUTE_SHORTCUTS.map((value) =>
        h("button", { type: "button", text: `${value}`, onclick: () => { minutes.value = String(value); this._minutes.set(task.id, String(value)); } }),
      ),
    );
    const error = h("p", { class: "form-error", role: "alert" });
    const submit = h("button", { type: "button", class: "primary", text: this._t("done.validate") });
    const refresh = () => {
      submit.disabled = activeCount > 0 && !member.getValue();
    };
    if (member.element) member.element.addEventListener("change", refresh);
    refresh();

    submit.onclick = async () => {
      const parsed = parseInteger(minutes.value, ...ACTUAL_MINUTES);
      if (parsed.error) {
        error.textContent = this._t("list.minutesError", { min: ACTUAL_MINUTES[0], max: ACTUAL_MINUTES[1] });
        return;
      }
      const message = { type: "household_maintenance/complete", task_id: task.id };
      if (parsed.value !== null) message.actual_minutes = parsed.value;
      const memberId = member.getValue();
      if (memberId) message.member_id = memberId;
      submit.disabled = true;
      const minutesText = parsed.value !== null ? this._t("list.minutesSuffix", { min: parsed.value }) : "";
      const outcome = await this._call(message, this._t("list.doneComplete", { title: task.title, minutes: minutesText }));
      if (outcome.ok) {
        this._minutes.delete(task.id);
        this._closeForm();
        if (outcome.result && outcome.result.undo_token) this._startUndo(task.id, outcome.result.undo_token, task.title, "done");
      } else {
        submit.disabled = false;
        error.textContent = outcome.error;
      }
    };

    const body = h(
      "form",
      { class: "task-form", novalidate: true, onsubmit: (ev) => { ev.preventDefault(); submit.click(); } },
      h("h2", { id: "hm-form-title", text: this._t("done.dialogTitle") }),
      h(
        "div",
        { class: "task-head" },
        task.display_icon ? h("ha-icon", { class: "task-icon", icon: task.display_icon }) : null,
        h("span", { text: task.title }),
      ),
      member.element ? h("div", {}, h("label", { htmlFor: member.element.id || "hm-done-member", text: this._t("done.member") }), member.element) : null,
      h("div", {}, h("label", { htmlFor: "hm-done-minutes", text: this._t("done.minutes") }), minutes, h("span", { class: "hint", text: this._t("done.minutesOptional") }), shortcuts),
      error,
      h(
        "div",
        { class: "form-buttons" },
        h("button", { type: "button", text: this._t("done.close"), onclick: () => this._closeForm() }),
        submit,
      ),
    );
    this._dialog.replaceChildren(body);
    if (typeof this._dialog.showModal === "function") this._dialog.showModal();
    else this._dialog.setAttribute("open", "");
    submit.focus();
  }

  _adminActions(task) {
    const group = h("span", { class: "admin-actions" });
    if (task.recurrence && task.recurrence.type === "triggered" && task.status === "dormant") {
      const trigger = h("button", {
        type: "button",
        text: this._t("admin.trigger"),
        "aria-label": this._t("admin.triggerAria", { title: task.title }),
        onclick: async () => {
          trigger.disabled = true;
          const outcome = await this._call({ type: "household_maintenance/trigger", task_id: task.id }, this._t("admin.triggered", { title: task.title }));
          trigger.disabled = false;
          if (!outcome.ok) this._showNotice(outcome.error, "error");
        },
      });
      group.append(trigger);
    }
    group.append(
      h("button", {
        type: "button",
        text: this._t("admin.edit"),
        "aria-label": this._t("admin.editAria", { title: task.title }),
        onclick: () => this._openForm(task),
      }),
    );
    const remove = h("button", {
      type: "button",
      class: "danger",
      text: this._t("admin.delete"),
      "aria-label": this._t("admin.deleteAria", { title: task.title }),
      onclick: async () => {
        if (!window.confirm(this._t("admin.deleteConfirm", { title: task.title }))) return;
        remove.disabled = true;
        const outcome = await this._call({ type: "household_maintenance/delete", task_id: task.id }, this._t("admin.deleted", { title: task.title }));
        remove.disabled = false;
        if (outcome.ok) this._expanded.delete(task.id);
        else this._showNotice(outcome.error, "error");
      },
    });
    group.append(remove);
    return group;
  }

  _recommendationsBlock(task) {
    if (!task.template_id) return null;
    const template = this._templateById(task.template_id);
    if (!template || !template.recommendations) return null;
    const rec = template.recommendations;
    const items = [];
    if (rec.why) items.push(h("h3", { text: this._t("rec.why") }), h("p", { text: rec.why }));
    if (rec.steps && rec.steps.length) {
      items.push(
        h("h3", { text: this._t("rec.steps") }),
        h("ol", {}, rec.steps.map((step) => h("li", { text: step }))),
      );
    }
    if (rec.materials && rec.materials.length) {
      items.push(
        h("h3", { text: this._t("rec.materials") }),
        h("ul", {}, rec.materials.map((material) => h("li", { text: material }))),
      );
    }
    if (rec.precautions && rec.precautions.length) {
      items.push(
        h(
          "div",
          { class: "precautions" },
          h("h3", { text: this._t("rec.precautions") }),
          h("ul", {}, rec.precautions.map((precaution) => h("li", { text: precaution }))),
        ),
      );
    }
    if (!items.length) return null;
    return h("section", { class: "rec-block" }, h("h3", { text: this._t("rec.title") }), items);
  }

  _detail(task, names, detailId) {
    const assignees = this._assigneeNames(task, names);
    const rows = [
      [this._t("detail.description"), task.description || this._t("detail.dash")],
      [this._t("detail.recurrence"), recurrenceText(task.recurrence, this._t, this._hass)],
      [this._t("detail.due"), task.due_at ? formatDate(this._hass, task.due_at) : this._t("detail.dash")],
      [this._t("detail.notice"), plural(task.advance_notice_days ?? 0, this._t("detail.dayOne"), this._t("detail.dayMany"))],
      [this._t("detail.estimated"), task.estimated_minutes ? `${task.estimated_minutes} min` : this._t("detail.dash")],
      [this._t("detail.effort"), this._t(`effort.${task.effort}`) || task.effort || this._t("detail.dash")],
      [this._t("detail.area"), this._areaName(task.area_id) || this._t("list.noArea")],
      (task.tags || []).length ? [this._t("detail.tags"), task.tags.map((id) => this._tagName(id)).join(", ")] : null,
      (task.assignees || []).length === 0
        ? [this._t("detail.assignees"), this._t("detail.unassigned")]
        : assignees.length
          ? [this._t("detail.assignees"), assignees.join(", ")]
          : null,
      [this._t("detail.risk"), task.concrete_risk ? this._t("detail.yes") : this._t("detail.no")],
      task.trigger ? [this._t("trigger.title"), this._t("trigger.linked", { name: entityName(this._hass, task.trigger.entity_id) })] : null,
      task.trigger ? [this._t("detail.triggerState"), triggerStateText(task, this._t, this._hass)] : null,
      [this._t("detail.lastDone"), task.last_completed_at ? formatDate(this._hass, task.last_completed_at) : this._t("detail.never")],
    ].filter(Boolean);

    const history = [...(task.history || [])].reverse();
    const historyList = history.length
      ? h(
          "ol",
          { reversed: true },
          history.map((entry) => {
            if (entry.kind === "postponed") {
              const parts = [
                this._t("detail.postponed", {
                  from: entry.from_due ? formatDate(this._hass, entry.from_due) : "",
                  to: entry.to_due ? formatDate(this._hass, entry.to_due) : "",
                }),
              ];
              const memberName = this._memberName(entry.member_id);
              if (memberName) parts.push(this._t("detail.by", { who: memberName }));
              return h("li", { text: parts.join(" · ") });
            }
            if (entry.declared) {
              return h("li", { text: `${formatDate(this._hass, entry.completed_at)} · ${this._t("detail.declared")}` });
            }
            const parts = [formatDate(this._hass, entry.completed_at)];
            if (entry.actual_minutes) parts.push(`${entry.actual_minutes} min`);
            const who = entry.user_id && names.get(entry.user_id);
            if (who) parts.push(this._t("detail.by", { who }));
            const memberName = this._memberName(entry.member_id);
            if (memberName) parts.push(this._t("detail.by", { who: memberName }));
            return h("li", { text: parts.join(" · ") });
          }),
        )
      : h("p", { class: "hint", text: this._t("detail.noHistory") });

    return h(
      "section",
      { class: "detail", id: detailId, "aria-label": this._t("list.detailAria", { title: task.title }) },
      h(
        "dl",
        {},
        rows.map(([term, value]) => [h("dt", { text: term }), h("dd", { text: value })]),
        this._isAdmin() ? [h("dt", { text: this._t("detail.id") }), h("dd", {}, this._taskIdField(task))] : null,
      ),
      this._recommendationsBlock(task),
      h("h3", { text: this._t("detail.history") }),
      historyList,
    );
  }

  _taskIdField(task) {
    const field = h("input", {
      class: "task-id",
      type: "text",
      readOnly: true,
      value: task.id,
      "aria-label": this._t("detail.idAria", { title: task.title }),
      onfocus: (ev) => ev.target.select(),
    });
    const copy = h("button", {
      type: "button",
      text: this._t("detail.copy"),
      "aria-label": this._t("detail.copyAria", { title: task.title }),
      onclick: async () => {
        let copied = false;
        try {
          if (navigator.clipboard && window.isSecureContext) {
            await navigator.clipboard.writeText(task.id);
            copied = true;
          }
        } catch (_) {
          copied = false;
        }
        if (!copied) {
          field.focus();
          field.select();
          try {
            copied = document.execCommand("copy");
          } catch (_) {
            copied = false;
          }
        }
        this._showNotice(copied ? this._t("detail.copied") : this._t("detail.copyFail"), copied ? "success" : "error");
      },
    });
    return h("span", { class: "id-group" }, field, copy);
  }

  // ---- admin form ------------------------------------------------------------

  _openForm(task) {
    if (!this._isAdmin()) return;
    if (this._scanCleanup) {
      this._scanCleanup();
      this._scanCleanup = null;
    }
    this._loadUsers();
    this._loadTags();
    this._dialog.replaceChildren(this._buildForm(task));
    if (typeof this._dialog.showModal === "function") this._dialog.showModal();
    else this._dialog.setAttribute("open", "");
    const title = this._dialog.querySelector("input[name=title]");
    if (title) title.focus();
  }

  _closeForm() {
    if (this._scanCleanup) {
      this._scanCleanup();
      this._scanCleanup = null;
    }
    if (typeof this._dialog.close === "function" && this._dialog.open) this._dialog.close();
    else {
      this._dialog.removeAttribute("open");
      this._dialog.replaceChildren();
    }
  }

  _entityPicker(initial) {
    if (typeof customElements !== "undefined" && customElements.get("ha-selector")) {
      const selector = document.createElement("ha-selector");
      selector.selector = { entity: {} };
      selector.value = initial || "";
      if (this._hass) selector.hass = this._hass;
      selector.addEventListener("value-changed", (ev) => {
        selector.value = (ev.detail && ev.detail.value) || "";
      });
      return { element: selector, getValue: () => String(selector.value || "").trim() };
    }
    const input = h("input", { type: "text", value: initial || "", placeholder: this._t("trigger.entityPlaceholder") });
    return { element: input, getValue: () => input.value.trim() };
  }

  _iconPicker(initial) {
    if (typeof customElements !== "undefined" && customElements.get("ha-icon-picker")) {
      const picker = document.createElement("ha-icon-picker");
      picker.value = initial || "";
      picker.addEventListener("value-changed", (ev) => {
        picker.value = (ev.detail && ev.detail.value) || "";
      });
      return { element: picker, getValue: () => String(picker.value || "").trim() };
    }
    const input = h("input", { type: "text", value: initial || "", placeholder: "mdi:broom" });
    return { element: input, getValue: () => input.value.trim() };
  }

  _triggerControls(existing, hint, prefix = "hm-trigger") {
    const saved = existing || {};
    const preset = hint || {};
    const selectedType = saved.type || preset.type || "";
    const type = h(
      "select",
      { name: "trigger_type" },
      h("option", { value: "", text: this._t("trigger.none"), selected: !selectedType }),
      h("option", { value: "state", text: this._t("trigger.state"), selected: selectedType === "state" }),
      h("option", { value: "cycle_end", text: this._t("trigger.cycle_end"), selected: selectedType === "cycle_end" }),
    );
    const picker = this._entityPicker(saved.entity_id || "");
    const to = h("input", {
      name: "trigger_to",
      type: "text",
      maxlength: "64",
      value: saved.type === "state" ? saved.to || "" : preset.type === "state" ? preset.to || "" : "",
    });
    const numberInput = (name, min, max, step, value) =>
      h("input", { name, type: "number", inputMode: "decimal", min: String(min), max: String(max), step: String(step), value: String(value) });
    const startAbove = numberInput("trigger_start_above", 0, 100000, 0.1, saved.start_above_w ?? preset.start_above_w ?? 10);
    const startFor = numberInput("trigger_start_for", 0, 240, 1, saved.start_for_min ?? preset.start_for_min ?? 5);
    const endBelow = numberInput("trigger_end_below", 0, 100000, 0.1, saved.end_below_w ?? preset.end_below_w ?? 3);
    const endFor = numberInput("trigger_end_for", 0, 240, 1, saved.end_for_min ?? preset.end_for_min ?? 5);
    const endCount = numberInput("trigger_end_count", 1, 10, 1, saved.end_count ?? 1);
    const maxMinutes = numberInput("trigger_max_minutes", 0, 1440, 1, saved.max_minutes ?? 0);
    const stateBox = h(
      "div",
      { class: "row" },
      labelled(`${prefix}-to`, this._t("trigger.to"), to),
    );
    const cycleBox = h(
      "div",
      { class: "trigger-cycle" },
      h("div", { class: "row" }, labelled(`${prefix}-start-above`, this._t("trigger.startAbove"), startAbove), labelled(`${prefix}-start-for`, this._t("trigger.startFor"), startFor)),
      h("div", { class: "row" }, labelled(`${prefix}-end-below`, this._t("trigger.endBelow"), endBelow), labelled(`${prefix}-end-for`, this._t("trigger.endFor"), endFor)),
      h(
        "div",
        { class: "row" },
        labelled(`${prefix}-end-count`, this._t("trigger.endCount"), endCount, this._t("trigger.endCountHint")),
        labelled(`${prefix}-max-minutes`, this._t("trigger.maxMinutes"), maxMinutes, this._t("trigger.maxMinutesHint")),
      ),
    );
    const typeField = labelled(`${prefix}-type`, this._t("trigger.type"), type);
    const entityField = labelled(`${prefix}-entity`, this._t("trigger.entity"), picker.element);
    const section = h(
      "fieldset",
      { class: "trigger-fields" },
      h("legend", { text: this._t("trigger.title") }),
      h("p", { class: "hint", text: this._t("trigger.hint") }),
      typeField,
      entityField,
      stateBox,
      cycleBox,
    );
    const sync = () => {
      stateBox.hidden = type.value !== "state";
      cycleBox.hidden = type.value !== "cycle_end";
    };
    type.addEventListener("change", sync);
    sync();
    const getTrigger = () =>
      this._triggerValues({ type, picker, to, startAbove, startFor, endBelow, endFor, endCount, maxMinutes });
    return { section, getTrigger, type };
  }

  _triggerValues(f) {
    const type = f.type.value;
    if (!type) return { trigger: null };
    const entityId = f.picker.getValue();
    if (!ENTITY_ID_RE.test(entityId) || entityId.length > 255) return { error: this._t("trigger.entityInvalid") };
    if (type === "state") {
      const to = f.to.value.trim();
      if (!to || to.length > 64) return { error: this._t("trigger.toRequired") };
      return { trigger: { type: "state", entity_id: entityId, to } };
    }
    const parse = (input, min, max, integer) => {
      const value = Number(input.value);
      if (input.value === "" || Number.isNaN(value) || value < min || value > max) return null;
      if (integer && !Number.isInteger(value)) return null;
      return value;
    };
    const startAbove = parse(f.startAbove, 0, 100000, false);
    const startFor = parse(f.startFor, 0, 240, true);
    const endBelow = parse(f.endBelow, 0, 100000, false);
    const endFor = parse(f.endFor, 0, 240, true);
    const endCount = parse(f.endCount, 1, 10, true);
    const maxMinutes = parse(f.maxMinutes, 0, 1440, true);
    if ([startAbove, startFor, endBelow, endFor, endCount, maxMinutes].includes(null) || endBelow >= startAbove) {
      return { error: this._t("trigger.boundsError") };
    }
    return {
      trigger: {
        type: "cycle_end",
        entity_id: entityId,
        start_above_w: startAbove,
        start_for_min: startFor,
        end_below_w: endBelow,
        end_for_min: endFor,
        end_count: endCount,
        max_minutes: maxMinutes,
      },
    };
  }

  _mobileDevices() {
    const devices = (this._hass && this._hass.devices) || {};
    return Object.values(devices)
      .filter((device) => (device.identifiers || []).some((identifier) => identifier[0] === "mobile_app"))
      .map((device) => ({ id: device.id, name: device.name_by_user || device.name || device.id }))
      .sort((a, b) => a.name.localeCompare(b.name));
  }

  _notifyControls(existing, prefix = "hm-f-notify") {
    const saved = existing || {};
    const chosen = new Set(saved.devices || []);
    const devices = this._mobileDevices();
    // A removed phone stays listed so the administrator can untick it.
    for (const id of chosen) {
      if (!devices.some((device) => device.id === id)) devices.push({ id, name: this._t("notify.unknownDevice") });
    }
    const enabled = h("input", { type: "checkbox", name: "notify_enabled", checked: Boolean(saved.enabled) });
    const enabledLabel = h("span", { text: this._t("notify.enabled") });
    const boxes = devices.map((device) => ({
      device,
      box: h("input", { type: "checkbox", name: "notify_devices", value: device.id, checked: chosen.has(device.id) }),
    }));
    const title = h("input", { type: "text", name: "notify_title", maxlength: "100", value: saved.title || "" });
    const message = h("textarea", { name: "notify_message", maxlength: "500", value: saved.message || "" });
    const channel = h("input", { type: "text", name: "notify_channel", maxlength: "64", value: saved.channel || "" });
    const homeValue = saved.home_only === true ? "yes" : saved.home_only === false ? "no" : "";
    const homeOnly = h(
      "select",
      { name: "notify_home_only" },
      [["", "notify.inherit"], ["yes", "notify.yes"], ["no", "notify.no"]].map(([value, key]) =>
        h("option", { value, text: this._t(key), selected: value === homeValue }),
      ),
    );
    homeOnly.value = homeValue;
    const field = (name, key, control, hint) => labelled(`${prefix}-${name}`, this._t(key), control, hint ? this._t(hint) : undefined);
    const details = h(
      "div",
      { class: "notify-details" },
      h(
        "fieldset",
        {},
        h("legend", { text: this._t("notify.devices") }),
        boxes.length
          ? boxes.map(({ device, box }) => h("label", { class: "check" }, box, device.name))
          : h("p", { class: "hint", text: this._t("notify.noDevices") }),
        h("p", { class: "hint", text: this._t("notify.devicesHint") }),
      ),
      field("title", "notify.heading", title, "notify.headingHint"),
      field("message", "notify.message", message, "notify.messageHint"),
      h("div", { class: "row" }, field("channel", "notify.channel", channel, "notify.channelHint"), field("home", "notify.homeOnly", homeOnly)),
    );
    const section = h(
      "fieldset",
      { class: "notify-fields" },
      h("legend", { text: this._t("notify.title") }),
      h("label", { class: "check" }, enabled, enabledLabel),
      details,
    );
    const sync = () => {
      details.hidden = !enabled.checked;
    };
    enabled.addEventListener("change", sync);
    sync();
    const getNotify = () => {
      const ids = boxes.filter(({ box }) => box.checked).map(({ device }) => device.id);
      const value = {
        enabled: Boolean(enabled.checked),
        devices: ids.length ? ids : null,
        title: title.value.trim() || null,
        message: message.value.trim() || null,
        channel: channel.value.trim() || null,
        home_only: homeOnly.value === "yes" ? true : homeOnly.value === "no" ? false : null,
      };
      const empty = !value.enabled && Object.entries(value).every(([key, item]) => key === "enabled" || item === null);
      return empty ? null : value;
    };
    const setTagMode = (recurrenceType, hasTags) => {
      enabledLabel.textContent = this._t(recurrenceType !== "triggered" && hasTags ? "notify.reminder" : "notify.enabled");
    };
    return { section, getNotify, setTagMode };
  }

  _tagControls(existing, onChange) {
    const selected = [...(existing || [])];
    const knownName = (id) => {
      const tag = (this._tags || []).find((item) => item.id === id);
      return tag ? tag.name : null;
    };
    const chips = h("div", { class: "tag-chips" });
    const status = h("p", { class: "tag-scan-status", role: "status", "aria-live": "polite" });
    const select = h("select", { name: "tags_add", "aria-label": this._t("tags.add") });
    const scanBtn = h("button", { type: "button", class: "primary", text: this._t("tags.scan") });
    const cancelBtn = h("button", { type: "button", text: this._t("tags.cancel") });
    let cancelHandler = null;
    cancelBtn.addEventListener("click", () => {
      if (cancelHandler) cancelHandler();
    });
    let scanState = null;
    const tagName = (id) => knownName(id) || this._t("tags.unknown");
    const redraw = (highlightId = null) => {
      chips.replaceChildren(
        ...selected.map((id) => {
          const name = tagName(id);
          const remove = h("button", {
            type: "button",
            class: "tag-remove",
            text: "×",
            "aria-label": this._t("tags.removeAria", { name }),
            onclick: () => {
              const index = selected.indexOf(id);
              if (index >= 0) selected.splice(index, 1);
              redraw();
              onChange();
            },
          });
          return h(
            "span",
            { class: id === highlightId ? "tag-chip highlight" : "tag-chip" },
            h("ha-icon", { icon: "mdi:nfc-variant" }),
            h("span", { text: name }),
            remove,
          );
        }),
      );
      const options = (this._tags || []).filter((tag) => !selected.includes(tag.id));
      select.replaceChildren(
        h("option", { value: "", text: this._t("tags.add") }),
        ...options.map((tag) => h("option", { value: tag.id, text: tag.name })),
      );
      select.value = "";
    };
    select.addEventListener("change", () => {
      const id = select.value;
      if (id && !selected.includes(id)) {
        selected.push(id);
        redraw(id);
        onChange();
      }
    });
    const stopScan = () => {
      if (scanState && scanState.timer) clearInterval(scanState.timer);
      scanState = null;
      cancelBtn.hidden = true;
      scanBtn.disabled = false;
    };
    const showFailure = () => {
      stopScan();
      status.className = "tag-scan-status error";
      status.replaceChildren(
        h("span", { text: this._t("tags.none") }),
        h("button", { type: "button", text: this._t("tags.retry"), onclick: () => startScan(true) }),
      );
    };
    const startScan = (retry = false) => {
      if (retry) {
        status.className = "tag-scan-status";
        status.replaceChildren();
      }
      const deadline = Date.now() + 60000;
      const state = { cancelled: false, timer: null };
      scanState = state;
      scanBtn.disabled = true;
      cancelBtn.hidden = false;
      const paint = () => {
        if (state.cancelled) return;
        const left = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
        status.className = "tag-scan-status";
        status.replaceChildren(h("span", { text: this._t("tags.scanning", { s: left }) }));
      };
      paint();
      state.timer = setInterval(paint, 1000);
      const cancel = () => {
        if (state.cancelled) return;
        state.cancelled = true;
        stopScan();
        status.className = "tag-scan-status";
        status.replaceChildren();
        this._hass.callWS({ type: "household_maintenance/scan_tag_cancel" }).catch(() => {});
      };
      cancelHandler = cancel;
      this._hass
        .callWS({ type: "household_maintenance/scan_tag" })
        .then((result) => {
          if (state.cancelled) return;
          stopScan();
          const tagId = result && result.tag_id;
          if (typeof tagId === "string" && tagId) {
            if (!selected.includes(tagId)) selected.push(tagId);
            const name = knownName(tagId) || tagId;
            redraw(tagId);
            onChange();
            status.className = "tag-scan-status success";
            status.replaceChildren(h("span", { text: this._t("tags.added", { name }) }));
          } else {
            showFailure();
          }
        })
        .catch((err) => {
          if (state.cancelled) return;
          stopScan();
          status.className = "tag-scan-status error";
          status.replaceChildren(h("span", { text: errorText(err, this._t) }));
        });
    };
    scanBtn.addEventListener("click", () => startScan(false));
    redraw();
    this._tagRefresh = () => redraw();
    if (!this._tagsLoaded) this._loadTags();
    this._scanCleanup = () => {
      this._tagRefresh = null;
      if (scanState) {
        const state = scanState;
        if (state.timer) clearInterval(state.timer);
        if (!state.cancelled) {
          state.cancelled = true;
          this._hass.callWS({ type: "household_maintenance/scan_tag_cancel" }).catch(() => {});
        }
        scanState = null;
      }
    };
    const section = h(
      "fieldset",
      { class: "tags-fields" },
      h("legend", { text: this._t("form.tags") }),
      chips,
      h("div", { class: "tag-add-row" }, select, scanBtn, cancelBtn),
      status,
      h("p", { class: "hint", text: this._t("tags.help") }),
    );
    cancelBtn.hidden = true;
    return { section, getTags: () => [...selected] };
  }

  _buildForm(task) {
    const editing = Boolean(task);
    const t = task || {};
    const recurrence = t.recurrence || { type: "interval", days: 30 };
    const field = (label, control, hint) => labelled(`hm-f-${control.name}`, label, control, hint);

    const title = h("input", { name: "title", required: true, value: t.title || "", autocomplete: "off" });
    const description = h("textarea", { name: "description", value: t.description || "" });
    const areas = this._areas();
    const area = h(
      "select",
      { name: "area_id" },
      h("option", { value: "", text: this._t("filter.noArea"), selected: !t.area_id }),
      areas.map((a) => h("option", { value: a.id, text: a.name, selected: a.id === t.area_id })),
      t.area_id && !areas.some((a) => a.id === t.area_id) ? h("option", { value: t.area_id, text: this._t("form.unknownArea"), selected: true }) : null,
    );
    const kind = h(
      "select",
      { name: "recurrence_type" },
      RECURRENCE_VALUES.map((value) => h("option", { value, text: this._t(`recurrence.${value}`), selected: value === recurrence.type })),
    );
    const days = h("input", { name: "days", type: "number", inputMode: "numeric", min: "1", step: "1", value: String(recurrence.days || 30) });
    const daysField = field(this._t("form.days"), days);
    const due = h("input", { name: "due_at", type: "datetime-local", value: toLocalInput(t.due_at) });
    const dueHint = h("span", { class: "hint" });
    const dueField = field(this._t("form.due"), due, dueHint);
    const triggeredHint = h("p", { class: "hint", text: this._t("form.triggeredHint") });
    const weekdays = this._weekdayCheckboxes(recurrence.type === "weekly" ? recurrence.weekdays : [], this._t("form.weekdays"));
    const everyWeeks = h("input", { name: "every_weeks", type: "number", inputMode: "numeric", min: "1", max: "4", step: "1", value: String(recurrence.every_weeks || 1) });
    const weeksField = field(this._t("form.everyWeeks"), everyWeeks);
    const weekTime = h("input", { name: "time", type: "time", value: recurrence.time || "08:00" });
    const timeField = field(this._t("form.weekTime"), weekTime);
    const notice = h("input", { name: "advance_notice_days", type: "number", inputMode: "numeric", min: "0", step: "1", value: String(t.advance_notice_days ?? 7) });
    const estimated = h("input", {
      name: "estimated_minutes",
      type: "number",
      inputMode: "numeric",
      min: String(ESTIMATED_MINUTES[0]),
      max: String(ESTIMATED_MINUTES[1]),
      step: "1",
      placeholder: this._t("form.optional"),
      value: t.estimated_minutes ? String(t.estimated_minutes) : "",
    });
    const effort = h(
      "select",
      { name: "effort" },
      EFFORT_VALUES.map((value) => h("option", { value, text: this._t(`effort.${value}`), selected: value === (t.effort || "medium") })),
    );
    const risk = h("input", { name: "concrete_risk", type: "checkbox", checked: Boolean(t.concrete_risk) });
    const lastDone = h("input", { name: "last_done_at", type: "datetime-local", value: "" });
    const trigger = this._triggerControls(t.trigger, null, "hm-f-trigger");
    const icon = this._iconPicker(t.icon || "");
    const notify = this._notifyControls(t.notify);
    const tags = this._tagControls(t.tags || [], () => sync());
    const grace = h("input", {
      name: "grace_days",
      type: "number",
      inputMode: "numeric",
      min: String(GRACE_DAYS_RANGE[0]),
      max: String(GRACE_DAYS_RANGE[1]),
      step: "1",
      value: String(t.grace_days ?? 0),
    });

    const users = this._users;
    const current = new Set(t.assignees || []);
    const userBoxes = (users || []).map((user) => ({
      user,
      box: h("input", { type: "checkbox", value: user.id, checked: editing && current.has(user.id) }),
    }));
    const assignees = h(
      "fieldset",
      {},
      h("legend", { text: this._t("form.assignees") }),
      users
        ? userBoxes.length
          ? userBoxes.map(({ user, box }) => h("label", { class: "check" }, box, user.name || user.id))
          : h("p", { class: "hint", text: this._t("form.noUsers") })
        : h("p", { class: "hint", text: this._t("form.usersUnavailable") }),
    );

    const error = h("p", { class: "form-error", role: "alert" });
    const submit = h("button", { type: "submit", class: "primary", text: editing ? this._t("form.save") : this._t("form.create") });

    const sync = () => {
      const type = kind.value;
      const isWeekly = type === "weekly";
      daysField.hidden = type !== "interval";
      weekdays.fieldset.hidden = !isWeekly;
      weeksField.hidden = !isWeekly;
      timeField.hidden = !isWeekly;
      dueField.hidden = type === "triggered" || isWeekly;
      triggeredHint.hidden = type !== "triggered";
      trigger.section.hidden = type !== "triggered";
      const hasTags = tags.getTags().length > 0;
      notify.section.hidden = type !== "triggered" && !hasTags;
      if (notify.setTagMode) notify.setTagMode(type, hasTags);
      due.required = type === "interval";
      dueHint.textContent = type === "interval" ? this._t("form.dueRequired") : this._t("form.dueOptional");
    };
    kind.addEventListener("change", sync);
    sync();

    const form = h(
      "form",
      {
        class: "task-form",
        novalidate: true,
        onsubmit: async (ev) => {
          ev.preventDefault();
          error.textContent = "";
          const built = this._formValues({ title, description, area, kind, days, weekdays: weekdays.boxes, everyWeeks, weekTime, due, notice, estimated, effort, risk, userBoxes, users, trigger, icon, grace, notify, tags });
          if (built.error) {
            error.textContent = built.error;
            return;
          }
          let message;
          if (editing) {
            const changes = this._changes(task, built);
            const lastDoneValue = fromLocalInput(lastDone.value);
            if (lastDoneValue) changes.last_done_at = lastDoneValue;
            if (!Object.keys(changes).length) {
              this._closeForm();
              this._showNotice(this._t("form.noChange"), "success");
              return;
            }
            message = { type: "household_maintenance/update", task_id: task.id, changes };
          } else {
            message = { type: "household_maintenance/create", ...this._createPayload(built) };
          }
          submit.disabled = true;
          const outcome = await this._call(message, editing ? this._t("form.updated", { title: built.values.title }) : this._t("form.created", { title: built.values.title }));
          submit.disabled = false;
          if (outcome.ok) this._closeForm();
          else error.textContent = outcome.error;
        },
      },
      h("h2", { id: "hm-form-title", text: editing ? this._t("form.editTitle") : this._t("form.newTitle") }),
      field(this._t("form.title"), title),
      field(this._t("form.description"), description),
      h("div", { class: "row" }, field(this._t("form.area"), area), field(this._t("form.recurrence"), kind)),
      h("div", { class: "row" }, daysField, dueField),
      weekdays.fieldset,
      h("div", { class: "row" }, weeksField, timeField),
      triggeredHint,
      trigger.section,
      tags.section,
      editing ? field(this._t("form.lastDone"), lastDone, this._t("form.lastDoneHint")) : null,
      h("div", { class: "row" }, field(this._t("form.notice"), notice, this._t("form.noticeHint")), field(this._t("form.estimated"), estimated)),
      field(this._t("form.effort"), effort),
      field(this._t("form.icon"), icon.element, this._t("form.iconHint")),
      h("div", { class: "row" }, field(this._t("form.grace"), grace, this._t("form.graceHint"))),
      assignees,
      h("label", { class: "check" }, risk, this._t("form.risk")),
      notify.section,
      error,
      h(
        "div",
        { class: "form-buttons" },
        h("button", { type: "button", text: this._t("form.cancel"), onclick: () => this._closeForm() }),
        submit,
      ),
    );
    return form;
  }

  _weekdayCheckboxes(selected, legendText, short = false) {
    const set = new Set(selected || []);
    const boxes = [];
    const labels = [];
    for (let day = 0; day <= 6; day += 1) {
      const box = h("input", { type: "checkbox", name: "weekdays", value: String(day), checked: set.has(day) });
      boxes.push(box);
      labels.push(h("label", { class: "check" }, box, weekdayName(this._hass, day, short ? "short" : "long")));
    }
    const fieldset = h("fieldset", {}, h("legend", { text: legendText }), labels);
    return { fieldset, boxes };
  }

  _formValues(f) {
    const title = f.title.value.trim();
    if (!title) return { error: this._t("form.titleRequired") };
    const type = f.kind.value;
    let recurrence = { type };
    if (type === "interval") {
      const days = parseInteger(f.days.value, 1);
      if (days.error || days.value === null) return { error: this._t("form.recurrenceError") };
      recurrence = { type, days: days.value };
    } else if (type === "weekly") {
      const weekdays = f.weekdays.filter((box) => box.checked).map((box) => Number(box.value)).sort((a, b) => a - b);
      if (!weekdays.length) return { error: this._t("form.weekdaysRequired") };
      const everyWeeks = parseInteger(f.everyWeeks.value, 1, 4);
      if (everyWeeks.error || everyWeeks.value === null) return { error: this._t("form.weeksError") };
      const time = f.weekTime.value;
      if (!/^([01]\d|2[0-3]):([0-5]\d)$/.test(time)) return { error: this._t("form.timeInvalid") };
      recurrence = { type, weekdays, every_weeks: everyWeeks.value, time };
    }
    let dueAt = null;
    if (type !== "triggered" && type !== "weekly") {
      dueAt = fromLocalInput(f.due.value);
      if (dueAt === undefined) return { error: this._t("form.dueInvalid") };
      if (type === "interval" && !dueAt) return { error: this._t("form.dueRequiredInterval") };
    }
    const notice = parseInteger(f.notice.value, 0);
    if (notice.error) return { error: this._t("form.noticeError") };
    const estimated = parseInteger(f.estimated.value, ...ESTIMATED_MINUTES);
    if (estimated.error) return { error: this._t("form.estimatedError", { min: ESTIMATED_MINUTES[0], max: ESTIMATED_MINUTES[1] }) };
    const grace = parseInteger(f.grace.value, ...GRACE_DAYS_RANGE);
    if (grace.error) return { error: this._t("form.graceError", { min: GRACE_DAYS_RANGE[0], max: GRACE_DAYS_RANGE[1] }) };
    let trigger = null;
    if (type === "triggered" && f.trigger) {
      const builtTrigger = f.trigger.getTrigger();
      if (builtTrigger.error) return { error: builtTrigger.error };
      trigger = builtTrigger.trigger;
    }
    const iconValue = f.icon.getValue();
    const tagsValue = f.tags ? f.tags.getTags() : [];
    const values = {
      title,
      description: f.description.value.trim() || null,
      area_id: f.area.value || null,
      recurrence,
      trigger,
      advance_notice_days: notice.value === null ? 7 : notice.value,
      grace_days: grace.value === null ? 0 : grace.value,
      estimated_minutes: estimated.value,
      effort: f.effort.value,
      concrete_risk: f.risk.checked,
      icon: iconValue || null,
      tags: tagsValue,
      notify: (type === "triggered" || tagsValue.length > 0) && f.notify ? f.notify.getNotify() : null,
    };
    if (f.users) values.assignees = f.userBoxes.filter(({ box }) => box.checked).map(({ user }) => user.id);
    return { values, dueAt, dueInput: f.due.value };
  }

  _createPayload(built) {
    const payload = { ...built.values };
    const type = payload.recurrence.type;
    if (type !== "triggered" && type !== "weekly" && built.dueAt) payload.due_at = built.dueAt;
    return payload;
  }

  _changes(task, built) {
    const changes = {};
    const values = built.values;
    for (const key of ["title", "description", "area_id", "advance_notice_days", "grace_days", "estimated_minutes", "effort", "concrete_risk", "icon"]) {
      const before = task[key] === undefined ? null : task[key];
      if (values[key] !== before) changes[key] = values[key];
    }
    const recurrenceChanged = JSON.stringify(values.recurrence) !== JSON.stringify(task.recurrence);
    if (recurrenceChanged) changes.recurrence = values.recurrence;
    const beforeTrigger = task.trigger || null;
    const afterTrigger = values.trigger || null;
    if (JSON.stringify(beforeTrigger) !== JSON.stringify(afterTrigger)) changes.trigger = afterTrigger;
    const canonical = (notify) => JSON.stringify(notify ? { ...notify, devices: notify.devices ? [...notify.devices].sort() : null } : null);
    if (canonical(values.notify) !== canonical(task.notify)) changes.notify = values.notify;
    const tagsBefore = [...(task.tags || [])].sort();
    const tagsAfter = [...(values.tags || [])].sort();
    if (JSON.stringify(tagsBefore) !== JSON.stringify(tagsAfter)) changes.tags = values.tags;
    if (values.assignees) {
      const known = new Set((this._users || []).map((u) => u.id));
      const before = (task.assignees || []).filter((id) => known.has(id)).sort();
      const after = [...values.assignees].sort();
      if (JSON.stringify(before) !== JSON.stringify(after)) changes.assignees = values.assignees;
    }
    if (values.recurrence.type !== "triggered" && values.recurrence.type !== "weekly" && (recurrenceChanged || built.dueInput !== toLocalInput(task.due_at))) {
      changes.due_at = built.dueAt;
    }
    return changes;
  }

  // ---- catalog ---------------------------------------------------------------

  _catalogTemplates() {
    const query = fold(this._catalogQuery.trim());
    return this._catalog.filter((template) => {
      if (template.retired) return false;
      if (this._catalogCategory !== "all" && template.category !== this._catalogCategory) return false;
      return !query || fold(template.defaults.title).includes(query);
    });
  }

  _renderCatalogList() {
    if (!this._catalogList) return;
    this._catalogSelectBtn.textContent = this._t("catalog.selectMultiple");
    const count = this._catalogSelected.size;
    if (count) this._catalogSelectBtn.textContent = `${this._t("catalog.selectMultiple")} (${formatNumber(this._hass, count)})`;
    this._catalogSelectBtn.disabled = count === 0;

    if (!this._catalogLoaded) {
      this._catalogList.replaceChildren(h("li", { class: "empty", text: this._t("catalog.loading") }));
      return;
    }
    if (this._catalogError) {
      this._catalogList.replaceChildren(h("li", { class: "error-box", role: "alert", text: this._catalogError }));
      return;
    }
    const templates = this._catalogTemplates();
    if (!templates.length) {
      this._catalogList.replaceChildren(
        h("li", { class: "empty", text: this._catalog.length ? this._t("catalog.noMatch") : this._t("catalog.empty") }),
      );
      return;
    }
    this._catalogList.replaceChildren(...templates.map((template) => this._templateCard(template)));
  }

  _activeAreaNames(template) {
    return (template.active || []).map((a) => this._areaName(a.area_id)).filter(Boolean);
  }

  _templateCard(template) {
    const defaults = template.defaults;
    const active = template.active || [];
    const activeNames = this._activeAreaNames(template);
    const selected = this._catalogSelected.has(template.id);

    const checkbox = h("input", {
      type: "checkbox",
      checked: selected,
      "aria-label": this._t("catalog.selectAria", { title: defaults.title }),
      onchange: (ev) => {
        if (ev.target.checked) this._catalogSelected.add(template.id);
        else this._catalogSelected.delete(template.id);
        this._renderCatalogList();
      },
    });

    const meta = [];
    if (defaults.effort) meta.push(h("li", { text: `${this._t("catalog.effort")} : ${this._t(`effort.${defaults.effort}`)}` }));
    if (defaults.estimated_minutes) meta.push(h("li", { text: `${this._t("catalog.duration")} : ≈ ${defaults.estimated_minutes} min` }));
    if (defaults.concrete_risk) meta.push(h("li", { text: this._t("catalog.risk") }));

    const body = [];
    const rec = template.recommendations || {};
    if (rec.why) body.push(h("h3", { text: this._t("catalog.why") }), h("p", { text: rec.why }));
    if (rec.steps && rec.steps.length) {
      body.push(h("h3", { text: this._t("catalog.steps") }), h("ol", {}, rec.steps.map((step) => h("li", { text: step }))));
    }
    if (rec.materials && rec.materials.length) {
      body.push(h("h3", { text: this._t("catalog.materials") }), h("ul", {}, rec.materials.map((material) => h("li", { text: material }))));
    }
    if (rec.precautions && rec.precautions.length) {
      body.push(
        h(
          "div",
          { class: "precautions" },
          h("h3", { text: this._t("catalog.precautions") }),
          h("ul", {}, rec.precautions.map((precaution) => h("li", { text: precaution }))),
        ),
      );
    }
    if (template.frequency) {
      const freq = template.frequency;
      body.push(
        h("h3", { text: this._t("catalog.frequency") }),
        h("p", {}, this._t("catalog.frequencyRange", { min: freq.min_days, max: freq.max_days })),
        freq.basis === "usage" ? h("p", { class: "hint", text: this._t("catalog.usageBasis") }) : null,
        h("p", { class: "hint", text: freq.reason }),
      );
    }

    return h(
      "li",
      { class: "template-card" },
      h(
        "div",
        { class: "template-head" },
        checkbox,
        h("h2", { text: defaults.title }),
        h("span", { class: "badge category", text: this._t(`category.${template.category}`) }),
        active.length ? h("span", { class: "badge active", text: this._t("catalog.active", { n: formatNumber(this._hass, active.length) }), title: activeNames.join(", ") }) : null,
      ),
      meta.length ? h("ul", { class: "meta" }, meta) : null,
      h("div", { class: "rec-block" }, body),
      h(
        "div",
        { class: "tpl-actions" },
        h("button", { type: "button", class: "primary", text: this._t("catalog.activate"), onclick: () => this._openActivation(template) }),
      ),
    );
  }

  _areaCheckboxes() {
    const areas = this._areas();
    const boxes = [];
    const labels = [];
    for (const area of areas) {
      const box = h("input", { type: "checkbox", name: "areas", value: area.id });
      boxes.push(box);
      labels.push(h("label", { class: "check" }, box, area.name));
    }
    return { boxes, labels };
  }

  _alreadyActiveNames(template, areaIds) {
    const active = new Set((template.active || []).map((a) => a.area_id));
    return areaIds.filter((id) => active.has(id)).map((id) => this._areaName(id) || id);
  }

  _activationItems(template, values) {
    const areas = values.areas || [];
    const base = { template_id: template.id };
    if (values.due) base.due_at = fromLocalInput(values.due);
    if (values.lastDone) base.last_done_at = fromLocalInput(values.lastDone);
    const type = template.defaults.recurrence.type;
    if (type === "interval" && values.freq !== null && values.freq !== undefined) base.recurrence_days = values.freq;
    if (type === "weekly" && values.recurrence) base.recurrence = values.recurrence;
    if (values.title !== undefined) base.title = values.title;
    if (values.estimated !== undefined) base.estimated_minutes = values.estimated;
    if (values.assignees !== undefined) base.assignees = values.assignees;
    if (values.trigger !== undefined) base.trigger = values.trigger;
    if (values.icon) base.icon = values.icon;
    if (values.grace_days !== undefined && values.grace_days !== null) base.grace_days = values.grace_days;
    if (!areas.length) return [base];
    return areas.map((areaId) => ({ ...base, area_id: areaId }));
  }

  _checkedAreas(boxes) {
    return boxes.filter((box) => box.checked).map((box) => box.value);
  }

  _weeklyRecurrence(boxes, everyWeeksValue, timeValue) {
    const weekdays = boxes.filter((box) => box.checked).map((box) => Number(box.value)).sort((a, b) => a - b);
    if (!weekdays.length) return { error: this._t("form.weekdaysRequired") };
    const everyWeeks = parseInteger(everyWeeksValue, 1, 4);
    if (everyWeeks.error || everyWeeks.value === null) return { error: this._t("form.weeksError") };
    if (!/^([01]\d|2[0-3]):([0-5]\d)$/.test(timeValue)) return { error: this._t("form.timeInvalid") };
    return { recurrence: { weekdays, every_weeks: everyWeeks.value, time: timeValue } };
  }

  _openActivation(template) {
    if (!this._isAdmin()) return;
    this._loadUsers();
    const defaults = template.defaults;
    const type = defaults.recurrence.type;
    const field = (label, control, hint) => labelled(`hm-a-${control.name}`, label, control, hint);

    const title = h("input", { name: "title", value: defaults.title });
    const areaBoxes = this._areaCheckboxes();
    const areaFieldset = h("fieldset", {}, h("legend", { text: this._t("activate.area") }), areaBoxes.labels);
    const warning = h("p", { class: "warning-inline" });
    const due = h("input", { name: "due_at", type: "datetime-local", value: "" });
    const lastDone = h("input", { name: "last_done_at", type: "datetime-local", value: "" });
    const freq = h("input", {
      name: "recurrence_days",
      type: "number",
      inputMode: "numeric",
      min: "1",
      step: "1",
      value: type === "interval" ? String(defaults.recurrence.days) : "",
    });
    const freqHint = template.frequency
      ? h("span", { class: "hint", text: this._t("activate.frequencyHint", { min: template.frequency.min_days, max: template.frequency.max_days }) })
      : null;
    const trigger = type === "triggered" ? this._triggerControls(null, template.trigger_hint, "hm-a-trigger") : null;
    const weekdays = type === "weekly" ? this._weekdayCheckboxes([], this._t("form.weekdays")) : null;
    const everyWeeks = h("input", { name: "every_weeks", type: "number", inputMode: "numeric", min: "1", max: "4", step: "1", value: String(defaults.recurrence.every_weeks || 1) });
    const weeksField = field(this._t("form.everyWeeks"), everyWeeks);
    const weekTime = h("input", { name: "time", type: "time", value: defaults.recurrence.time || "08:00" });
    const timeField = field(this._t("form.weekTime"), weekTime);
    const estimated = h("input", {
      name: "estimated_minutes",
      type: "number",
      inputMode: "numeric",
      min: String(ESTIMATED_MINUTES[0]),
      max: String(ESTIMATED_MINUTES[1]),
      step: "1",
      placeholder: this._t("form.optional"),
      value: defaults.estimated_minutes ? String(defaults.estimated_minutes) : "",
    });
    const icon = this._iconPicker(template.icon || "");
    const graceDefault = type === "interval" && template.frequency
      ? Math.max(0, template.frequency.max_days - defaults.recurrence.days)
      : 0;
    const grace = h("input", {
      name: "grace_days",
      type: "number",
      inputMode: "numeric",
      min: String(GRACE_DAYS_RANGE[0]),
      max: String(GRACE_DAYS_RANGE[1]),
      step: "1",
      value: String(graceDefault),
    });

    const users = this._users;
    const userBoxes = (users || []).map((user) => ({ user, box: h("input", { type: "checkbox", value: user.id }) }));
    const assignees = h(
      "fieldset",
      {},
      h("legend", { text: this._t("activate.assignees") }),
      users
        ? userBoxes.length
          ? userBoxes.map(({ user, box }) => h("label", { class: "check" }, box, user.name || user.id))
          : h("p", { class: "hint", text: this._t("form.noUsers") })
        : h("p", { class: "hint", text: this._t("form.usersUnavailable") }),
    );

    const error = h("p", { class: "form-error", role: "alert" });
    const submit = h("button", { type: "submit", class: "primary" });

    const refreshArea = () => {
      const selected = this._checkedAreas(areaBoxes.boxes);
      const count = selected.length || 1;
      submit.textContent = count === 1 ? this._t("activate.createOne") : this._t("activate.createMany", { n: count });
      const dup = this._alreadyActiveNames(template, selected);
      warning.textContent = dup.length ? this._t("activate.alreadyActiveAreas", { areas: namesList(this._hass, dup) }) : "";
    };
    areaBoxes.boxes.forEach((box) => box.addEventListener("change", refreshArea));
    refreshArea();

    const form = h(
      "form",
      {
        class: "task-form",
        novalidate: true,
        onsubmit: async (ev) => {
          ev.preventDefault();
          error.textContent = "";
          let weeklyRecurrence = null;
          if (type === "weekly") {
            const parsed = this._weeklyRecurrence(weekdays.boxes, everyWeeks.value, weekTime.value);
            if (parsed.error) {
              error.textContent = parsed.error;
              return;
            }
            weeklyRecurrence = parsed.recurrence;
          }
          const freqParsed = type === "interval" ? parseInteger(freq.value, 1) : { value: null };
          if (type === "interval" && (freqParsed.error || freqParsed.value === null)) {
            error.textContent = this._t("form.recurrenceError");
            return;
          }
          const estimatedParsed = parseInteger(estimated.value, ...ESTIMATED_MINUTES);
          if (estimatedParsed.error) {
            error.textContent = this._t("form.estimatedError", { min: ESTIMATED_MINUTES[0], max: ESTIMATED_MINUTES[1] });
            return;
          }
          const graceParsed = parseInteger(grace.value, ...GRACE_DAYS_RANGE);
          if (graceParsed.error) {
            error.textContent = this._t("form.graceError", { min: GRACE_DAYS_RANGE[0], max: GRACE_DAYS_RANGE[1] });
            return;
          }
          let triggerValue;
          if (trigger) {
            const builtTrigger = trigger.getTrigger();
            if (builtTrigger.error) {
              error.textContent = builtTrigger.error;
              return;
            }
            triggerValue = builtTrigger.trigger;
          }
          const items = this._activationItems(template, {
            areas: this._checkedAreas(areaBoxes.boxes),
            due: due.value,
            lastDone: lastDone.value,
            freq: type === "interval" ? freqParsed.value : null,
            recurrence: weeklyRecurrence,
            title: title.value.trim() || defaults.title,
            estimated: estimatedParsed.value,
            assignees: userBoxes.filter(({ box }) => box.checked).map(({ user }) => user.id),
            trigger: triggerValue,
            icon: icon.getValue() || null,
            grace_days: graceParsed.value === null ? 0 : graceParsed.value,
          });
          if (items.length > MAX_ACTIVATION_ITEMS) {
            error.textContent = this._t("activate.tooMany", { total: items.length, max: MAX_ACTIVATION_ITEMS });
            return;
          }
          submit.disabled = true;
          const outcome = await this._call(
            { type: "household_maintenance/activate", items, language: this._hass.locale ? this._hass.locale.language : undefined },
            this._t("activate.success", { title: title.value.trim() || defaults.title }),
          );
          submit.disabled = false;
          if (outcome.ok) {
            this._catalogSelected.clear();
            this._closeForm();
            this._loadCatalog();
          } else error.textContent = outcome.error;
        },
      },
      h("h2", { id: "hm-form-title", text: this._t("activate.title") }),
      field(this._t("activate.titleLabel"), title),
      areaFieldset,
      h("p", { class: "hint", text: this._t("activate.areaHint") }),
      warning,
      h("div", { class: "row" }, field(this._t("activate.due"), due, this._t("activate.dueHint")), field(this._t("activate.lastDone"), lastDone)),
      type === "interval" ? field(this._t("activate.frequency"), freq, freqHint) : null,
      type === "weekly" ? weekdays.fieldset : null,
      type === "weekly" ? h("div", { class: "row" }, weeksField, timeField) : null,
      trigger ? trigger.section : null,
      field(this._t("activate.estimated"), estimated),
      labelled("hm-a-icon", this._t("form.icon"), icon.element, this._t("form.iconHint")),
      type === "interval" ? field(this._t("form.grace"), grace, this._t("form.graceHint")) : null,
      assignees,
      error,
      h(
        "div",
        { class: "form-buttons" },
        h("button", { type: "button", text: this._t("form.cancel"), onclick: () => this._closeForm() }),
        submit,
      ),
    );
    this._dialog.replaceChildren(form);
    if (typeof this._dialog.showModal === "function") this._dialog.showModal();
    else this._dialog.setAttribute("open", "");
    title.focus();
  }

  _openGroupActivation() {
    if (!this._isAdmin() || !this._catalogSelected.size) return;
    const templates = this._catalog.filter((template) => this._catalogSelected.has(template.id) && !template.retired);
    if (!templates.length) return;

    const rows = templates.map((template) => {
      const type = template.defaults.recurrence.type;
      const areaBoxes = this._areaCheckboxes();
      const warning = h("span", { class: "warning-inline" });
      const refreshArea = () => {
        const dup = this._alreadyActiveNames(template, this._checkedAreas(areaBoxes.boxes));
        warning.textContent = dup.length ? this._t("activate.alreadyActiveAreas", { areas: namesList(this._hass, dup) }) : "";
      };
      areaBoxes.boxes.forEach((box) => box.addEventListener("change", refreshArea));
      const areaCell = h("div", { class: "area-checkboxes" }, areaBoxes.labels, warning);
      const due = h("input", { name: "due_at", type: "datetime-local", value: "" });
      const lastDone = h("input", { name: "last_done_at", type: "datetime-local", value: "" });
      const freq = h("input", {
        name: "recurrence_days",
        type: "number",
        inputMode: "numeric",
        min: "1",
        step: "1",
        value: type === "interval" ? String(template.defaults.recurrence.days) : "",
      });
      const freqRange = template.frequency
        ? h("span", { class: "freq-range", text: this._t("group.frequencyRange", { min: template.frequency.min_days, max: template.frequency.max_days }) })
        : null;
      const usageNote = template.frequency && template.frequency.basis === "usage"
        ? h("span", { class: "freq-range", text: this._t("catalog.usageBasis") })
        : null;
      const weekdays = type === "weekly" ? this._weekdayCheckboxes([], this._t("form.weekdays"), true) : null;
      const everyWeeks = type === "weekly"
        ? h("input", { name: "every_weeks", type: "number", inputMode: "numeric", min: "1", max: "4", step: "1", value: String(template.defaults.recurrence.every_weeks || 1) })
        : null;
      const weekTime = type === "weekly"
        ? h("input", { name: "time", type: "time", value: template.defaults.recurrence.time || "08:00" })
        : null;
      const freqCell =
        type === "interval"
          ? h("span", { class: "freq-group" }, freq, freqRange, usageNote)
          : type === "weekly"
            ? h("span", { class: "freq-group" }, weekdays.fieldset, everyWeeks, weekTime)
            : h("span", { text: this._t("detail.dash") });
      return { template, areaBoxes, areaCell, due, lastDone, freq, type, weekdays, everyWeeks, weekTime, freqCell };
    });

    const error = h("p", { class: "form-error", role: "alert" });
    const submit = h("button", { type: "submit", class: "primary" });

    const refreshSubmit = () => {
      const total = rows.reduce((sum, { areaBoxes }) => sum + (this._checkedAreas(areaBoxes.boxes).length || 1), 0);
      submit.textContent = total === 1 ? this._t("activate.createOne") : this._t("activate.createMany", { n: total });
    };
    rows.forEach(({ areaBoxes }) => areaBoxes.boxes.forEach((box) => box.addEventListener("change", refreshSubmit)));
    refreshSubmit();

    const th = (text, cls) => h("th", { class: cls, text });
    const thead = h(
      "thead",
      {},
      h(
        "tr",
        {},
        th(this._t("group.headingModel")),
        th(this._t("group.headingArea"), "col-area"),
        th(this._t("group.headingDue"), "col-due"),
        th(this._t("group.headingLastDone"), "col-lastdone"),
        th(this._t("group.headingFrequency"), "col-freq"),
      ),
    );
    const tbody = h(
      "tbody",
      {},
      rows.map(({ template, areaCell, due, lastDone, freqCell }) =>
        h(
          "tr",
          {},
          h("td", { "data-label": this._t("group.headingModel"), class: "model-name", text: template.defaults.title }),
          h("td", { "data-label": this._t("group.headingArea"), class: "col-area" }, areaCell),
          h("td", { "data-label": this._t("group.headingDue"), class: "col-due" }, due),
          h("td", { "data-label": this._t("group.headingLastDone"), class: "col-lastdone" }, lastDone),
          h("td", { "data-label": this._t("group.headingFrequency"), class: "col-freq" }, freqCell),
        ),
      ),
    );

    const form = h(
      "form",
      {
        class: "task-form",
        novalidate: true,
        onsubmit: async (ev) => {
          ev.preventDefault();
          error.textContent = "";
          const items = [];
          for (const { template, areaBoxes, due, lastDone, freq, type, weekdays, everyWeeks, weekTime } of rows) {
            let recurrence = null;
            if (type === "weekly") {
              const parsed = this._weeklyRecurrence(weekdays.boxes, everyWeeks.value, weekTime.value);
              if (parsed.error) {
                error.textContent = `${template.defaults.title} : ${parsed.error}`;
                return;
              }
              recurrence = parsed.recurrence;
            }
            const freqParsed = type === "interval" ? parseInteger(freq.value, 1) : { value: null };
            if (type === "interval" && (freqParsed.error || freqParsed.value === null)) {
              error.textContent = `${template.defaults.title} : ${this._t("form.recurrenceError")}`;
              return;
            }
            items.push(
              ...this._activationItems(template, {
                areas: this._checkedAreas(areaBoxes.boxes),
                due: due.value,
                lastDone: lastDone.value,
                freq: type === "interval" ? freqParsed.value : null,
                recurrence,
              }),
            );
          }
          if (items.length > MAX_ACTIVATION_ITEMS) {
            error.textContent = this._t("activate.tooMany", { total: items.length, max: MAX_ACTIVATION_ITEMS });
            return;
          }
          submit.disabled = true;
          const outcome = await this._call(
            { type: "household_maintenance/activate", items, language: this._hass.locale ? this._hass.locale.language : undefined },
            this._t("group.success", { n: items.length }),
          );
          submit.disabled = false;
          if (outcome.ok) {
            this._catalogSelected.clear();
            this._closeForm();
            this._loadCatalog();
          } else error.textContent = this._t("activate.failure") + " " + outcome.error;
        },
      },
      h("h2", { id: "hm-form-title", text: this._t("group.title", { n: templates.length }) }),
      h("p", { class: "hint", text: this._t("activate.dueHint") }),
      h("table", { class: "activate-table" }, thead, tbody),
      error,
      h(
        "div",
        { class: "form-buttons" },
        h("button", { type: "button", text: this._t("form.cancel"), onclick: () => this._closeForm() }),
        submit,
      ),
    );
    this._dialog.replaceChildren(form);
    if (typeof this._dialog.showModal === "function") this._dialog.showModal();
    else this._dialog.setAttribute("open", "");
  }
}

if (!customElements.get("household-maintenance-panel")) {
  customElements.define("household-maintenance-panel", HouseholdMaintenancePanel);
}
