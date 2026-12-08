import { SimpleChange } from '@angular/core';
import { OrganismePickerComponent } from './organisme-picker.component';

describe('OrganismePickerComponent', () => {
  const organismes = [
    { id_organisme: 1, nom_organisme: "Conservatoire d'espaces naturels de Normandie" },
    { id_organisme: 2, nom_organisme: 'Région Normandie' },
    { id_organisme: 3, nom_organisme: 'Office français de la biodiversité' },
  ];

  function picker(initialQuery: string): OrganismePickerComponent {
    const c = new OrganismePickerComponent();
    c.organismes = organismes;
    c.initialQuery = initialQuery;
    c.ngOnChanges({
      organismes: new SimpleChange(undefined, organismes, true),
      initialQuery: new SimpleChange(undefined, initialQuery, true),
    });
    return c;
  }

  it('rapproche un nom saisi approximatif, sans tenir compte des accents', () => {
    const c = picker('conservatoire espaces naturels normandie');
    expect(c.suggestions[0].id_organisme).toBe(1);
    expect(c.suggestions.map((o) => o.id_organisme)).toContain(2);
  });

  it('accepte un début de mot', () => {
    expect(picker('biodiv').suggestions.map((o) => o.id_organisme)).toEqual([3]);
  });

  it("ignore les mots vides : « de la » ne suffit pas à proposer un organisme", () => {
    expect(picker('de la').suggestions).toEqual([]);
  });

  it('le parent peut vider le choix', () => {
    const c = picker('');
    c.choisir(organismes[0]);
    c.value = null;
    c.ngOnChanges({ value: new SimpleChange(organismes[0], null, false) });
    expect(c.choisi).toBeNull();
  });
});
