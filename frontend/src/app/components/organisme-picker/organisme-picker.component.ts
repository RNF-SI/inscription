import { Component, EventEmitter, Input, OnChanges, Output, SimpleChanges } from '@angular/core';
import { OrganismeRefDto } from 'src/app/services/api.service';

/** Mots trop fréquents dans les noms d'organismes pour départager quoi que ce soit. */
const MOTS_VIDES = new Set(['de', 'du', 'des', 'la', 'le', 'les', 'l', 'd', 'et', 'en', 'au', 'aux', 'a']);

function mots(texte: string): string[] {
  return (texte || '')
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .toLowerCase()
    .split(/[^a-z0-9]+/)
    .filter((m) => m && !MOTS_VIDES.has(m));
}

/**
 * Choix d'un organisme du référentiel à partir d'un nom approximatif.
 *
 * Sert à rapprocher le nom qu'une personne a tapé hors liste à l'inscription
 * (« Ajouter votre organisme ») de l'organisme qui existe déjà — le cas le plus
 * fréquent : elle ne l'a pas trouvé. Les suggestions sont classées par nombre de mots
 * en commun plutôt que filtrées sur la chaîne exacte, qui ne laisserait rien passer
 * à la moindre différence d'écriture.
 */
@Component({
  standalone: false,
  selector: 'app-organisme-picker',
  templateUrl: './organisme-picker.component.html',
})
export class OrganismePickerComponent implements OnChanges {
  @Input() organismes: OrganismeRefDto[] = [];
  /** Texte de départ de la recherche, typiquement le nom saisi par la personne. */
  @Input() initialQuery = '';
  @Input() disabled = false;
  @Input() placeholder = 'Rechercher un organisme du référentiel';
  /** Facultatif : permet au parent de vider le choix (après enregistrement, par exemple). */
  @Input() value: OrganismeRefDto | null | undefined;
  @Output() selected = new EventEmitter<OrganismeRefDto | null>();

  query = '';
  choisi: OrganismeRefDto | null = null;
  suggestions: OrganismeRefDto[] = [];
  ouvert = false;

  private index: { org: OrganismeRefDto; mots: Set<string> }[] = [];

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['organismes']) {
      this.index = (this.organismes || []).map((org) => ({ org, mots: new Set(mots(org.nom_organisme)) }));
    }
    if (changes['value'] && !changes['value'].firstChange && (this.value ?? null) !== this.choisi) {
      this.choisi = this.value ?? null;
      if (!this.choisi) {
        this.query = '';
      }
    }
    if (changes['initialQuery'] && !this.choisi && !this.query) {
      this.query = this.initialQuery || '';
    }
    this.rechercher();
  }

  onInput(): void {
    this.ouvert = true;
    this.rechercher();
  }

  onFocus(): void {
    this.ouvert = true;
    this.rechercher();
  }

  onBlur(): void {
    // Laisse le clic sur une suggestion aboutir avant de fermer la liste.
    setTimeout(() => (this.ouvert = false), 150);
  }

  choisir(org: OrganismeRefDto): void {
    this.choisi = org;
    this.ouvert = false;
    this.selected.emit(org);
  }

  changer(): void {
    this.choisi = null;
    this.ouvert = true;
    this.selected.emit(null);
    this.rechercher();
  }

  private rechercher(): void {
    const recherches = mots(this.query);
    if (!recherches.length) {
      this.suggestions = [];
      return;
    }
    const scores = this.index
      .map(({ org, mots: motsOrg }) => {
        let score = 0;
        for (const m of recherches) {
          if (motsOrg.has(m)) {
            score += 2;
          } else if ([...motsOrg].some((o) => o.startsWith(m))) {
            score += 1;
          }
        }
        return { org, score };
      })
      .filter((s) => s.score > 0);
    scores.sort((a, b) => b.score - a.score || a.org.nom_organisme.localeCompare(b.org.nom_organisme, 'fr'));
    this.suggestions = scores.slice(0, 8).map((s) => s.org);
  }
}
