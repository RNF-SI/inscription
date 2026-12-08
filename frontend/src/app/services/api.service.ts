import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';
import { environment } from 'src/environments/environment';

export interface ApplicationDto {
  slug: string;
  nom: string;
  url: string;
  image: string;
  description: string;
  managed_by_si: boolean;
  requires_access_request: boolean;
  keycloak_client_id?: string;
  member_count?: number | null;
  admin_count?: number | null;
  counts_updated_at?: string | null;
}

export interface ApplicationCatalogInput {
  slug: string;
  nom: string;
  url?: string;
  description?: string;
  managed_by_si: boolean;
  requires_access_request: boolean;
  keycloak_client_id?: string;
}

export interface ApplicationMemberDto {
  keycloak_sub: string;
  email: string;
  first_name: string;
  last_name: string;
  username: string;
  label: string;
}

export interface ApplicationMembersPageDto {
  application: ApplicationDto;
  members: ApplicationMemberDto[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface ApplicationDualMembersDto {
  application: ApplicationDto;
  members: ApplicationMemberDto[];
  available: ApplicationMemberDto[];
}

export interface MeApplicationRow {
  application: ApplicationDto;
  access_status: string;
}

export interface KeycloakPublicConfig {
  keycloakUrl: string;
  realm: string;
  clientId: string;
}

export interface MeResponse {
  profile: {
    keycloak_sub: string;
    email: string;
    username: string;
    first_name: string;
    last_name: string;
    fonction?: string;
    organisme?: string;
    is_super_admin: boolean;
    legacy_id_role: number | null;
    // Identifiant connu des applications historiques. Il diffère de celui de
    // Keycloak pour les comptes que l'import a dû renommer ; username_diverges
    // dit s'il faut inviter l'usager à régulariser.
    legacy_username?: string;
    username_diverges?: boolean;
  };
  applications: MeApplicationRow[];
  reserves: { area_code: string; area_name: string; referent: boolean; referent_valid: boolean; referent_pending?: boolean }[];
  is_app_admin: boolean;
  is_reserve_referent?: boolean;
  unread_notifications: number;
}

export type NotificationAdminTab = 'requests' | 'reserves' | 'user-access' | 'applications';

export interface NotificationDto {
  id: number;
  title: string;
  body: string;
  read: boolean;
  admin_tab?: NotificationAdminTab | '';
  created_at: string;
}

export interface ReserveOptionDto {
  area_code: string;
  area_name: string;
  principal?: boolean;
}

export interface ReferentReserveMemberDto {
  sub: string;
  email: string;
  first_name: string;
  last_name: string;
  username: string;
  pending_removal_request?: boolean;
}

export interface SynchroRadisPassageDto {
  id: number;
  declencheur: 'bouton' | 'commande' | 'minuteur';
  a_blanc: boolean;
  started_at: string;
  finished_at: string | null;
  ok: boolean | null;
  error: string;
  report: {
    a_blanc?: boolean;
    reserves?: {
      radis: number;
      creees: string[];
      modifiees: number;
      inchangees: number;
      supprimees: [string, string][];
      declassees: number;
      ignorees: [string, string][];
      absentes_ref_geo: string[];
      ref_geo_consulte: boolean;
    };
    organismes?: {
      radis: number;
      rattaches: number;
      renommes: [number, string, string][];
      crees: [number | null, string][];
      adoptes: number;
      sans_correspondance: number;
      uuid_partage: [number, string, string][];
      non_creables: [number, string][];
      disparus_de_radis: [number, string][];
      creation_active: boolean;
    };
    liens?: { crees: number; modifies: number; supprimes: number };
  };
}

export interface SynchroRadisEtatDto {
  configure: boolean;
  passages: SynchroRadisPassageDto[];
}

export interface ReferentReserveMembersRowDto {
  reserve: { area_code: string; area_name: string };
  can_request_removal?: boolean;
  can_direct_remove?: boolean;
  can_direct_add?: boolean;
  members: ReferentReserveMemberDto[];
}

export interface AdminReserveMemberRemovalRequestDto {
  id: number;
  reserve: { area_code: string; area_name: string };
  requester_email: string;
  requester_name: string;
  target_sub: string;
  target_email: string;
  target_first_name: string;
  target_last_name: string;
  reason: string;
  created_at: string;
}

export interface AdminReserveReferentRequestDto {
  id: number;
  reserve: { area_code: string; area_name: string };
  user_sub: string;
  user_email: string;
  user_first_name: string;
  user_last_name: string;
  user_fonction?: string;
}

export interface ApplicationAdminUserDto {
  keycloak_sub: string;
  email: string;
  first_name: string;
  last_name: string;
}

export interface ApplicationAdminsRowDto {
  application: ApplicationDto;
  admins: ApplicationAdminUserDto[];
}

export interface KeycloakUserSuggestionDto {
  keycloak_sub: string;
  email: string;
  first_name: string;
  last_name: string;
  username: string;
  label: string;
}

export interface UserApplicationAccessRowDto {
  application: ApplicationDto;
  has_access: boolean;
  auto_granted: boolean;
  editable: boolean;
  pending_request: boolean;
}

export interface OrganismeRefDto {
  /** null quand le groupe Keycloak ne correspond à aucun organisme du référentiel. */
  id_organisme: number | null;
  nom_organisme: string;
}

export interface UserApplicationAccessDto {
  user: KeycloakUserSuggestionDto;
  organisme: OrganismeRefDto | null;
  applications: UserApplicationAccessRowDto[];
}

export interface AdminRegistrationDto {
  public_id: string;
  status: string;
  email: string;
  first_name: string;
  last_name: string;
  fonction: string;
  /** Organisme du référentiel, vide si la personne a tapé un nom hors liste. */
  organisme: string;
  id_organisme: number | null;
  /** Nom tapé dans « Ajouter votre organisme », à rapprocher du référentiel. */
  organisme_saisi: string;
}

/** Choix du super-admin pour une demande sans organisme du référentiel. */
export type SuperApproveOrganisme = { id_organisme: number } | { sans_organisme: true };

@Injectable({ providedIn: 'root' })
export class ApiService {
  constructor(private http: HttpClient) {}

  getKeycloakPublicConfig(): Observable<KeycloakPublicConfig> {
    return this.http.get<KeycloakPublicConfig>(`${environment.apiUrl}/auth/keycloak-config/`);
  }

  getApplications(): Observable<ApplicationDto[]> {
    return this.http.get<ApplicationDto[]>(`${environment.apiUrl}/applications/`);
  }

  getMe(): Observable<MeResponse> {
    return this.http.get<MeResponse>(`${environment.apiUrl}/me/`);
  }

  updateMe(payload: {
    username?: string;
    email?: string;
    first_name?: string;
    last_name?: string;
    fonction?: string;
  }): Observable<MeResponse> {
    return this.http.patch<MeResponse>(`${environment.apiUrl}/me/`, payload);
  }

  getMyReserveOptions(): Observable<ReserveOptionDto[]> {
    return this.http.get<ReserveOptionDto[]>(`${environment.apiUrl}/me/reserve-options/`);
  }

  /**
   * Change le mot de passe de l'utilisateur connecté.
   *
   * Passe obligatoirement par la plateforme : la console de compte Keycloak
   * n'écrirait que dans Keycloak, et l'ancien mot de passe resterait valable sur
   * les applications qui lisent encore la base historique.
   */
  changeMyPassword(payload: {
    current_password: string;
    new_password: string;
    new_password_confirmation: string;
  }): Observable<unknown> {
    return this.http.post(`${environment.apiUrl}/me/password/`, payload);
  }

  /** Demande un lien de réinitialisation. Route publique. */
  requestPasswordReset(email: string): Observable<unknown> {
    return this.http.post(`${environment.apiUrl}/password-reset/`, { email });
  }

  /** Réinitialise le mot de passe à partir du jeton reçu par e-mail. */
  confirmPasswordReset(payload: {
    token: string;
    new_password: string;
    new_password_confirmation: string;
  }): Observable<unknown> {
    return this.http.post(`${environment.apiUrl}/password-reset/confirm/`, payload);
  }

  addMyReserve(areaCode: string): Observable<unknown> {
    return this.http.post(`${environment.apiUrl}/me/reserves/${areaCode}/`, {});
  }

  removeMyReserve(areaCode: string): Observable<unknown> {
    return this.http.delete(`${environment.apiUrl}/me/reserves/${areaCode}/`);
  }

  requestMyReserveReferent(areaCode: string): Observable<unknown> {
    return this.http.post(`${environment.apiUrl}/me/reserves/${areaCode}/referent-request/`, {});
  }

  getReferentReserveMembers(): Observable<ReferentReserveMembersRowDto[]> {
    return this.http.get<ReferentReserveMembersRowDto[]>(`${environment.apiUrl}/me/referent/reserves-members/`);
  }

  requestReserveMemberRemoval(
    areaCode: string,
    payload: { target_sub: string; target_email?: string; target_first_name?: string; target_last_name?: string; reason: string }
  ): Observable<unknown> {
    return this.http.post(`${environment.apiUrl}/me/referent/reserves/${areaCode}/removal-requests/`, payload);
  }

  getSynchroRadis(): Observable<SynchroRadisEtatDto> {
    return this.http.get<SynchroRadisEtatDto>(`${environment.apiUrl}/admin/synchro-radis/`);
  }

  lancerSynchroRadis(aBlanc: boolean): Observable<SynchroRadisPassageDto> {
    return this.http.post<SynchroRadisPassageDto>(`${environment.apiUrl}/admin/synchro-radis/`, {
      a_blanc: aBlanc,
    });
  }

  directRemoveReserveMember(areaCode: string, userSub: string): Observable<unknown> {
    return this.http.post(`${environment.apiUrl}/admin/reserves/${areaCode}/members/${userSub}/remove/`, {});
  }

  directAddReserveMember(areaCode: string, email: string): Observable<unknown> {
    return this.http.post(`${environment.apiUrl}/admin/reserves/${areaCode}/members/add/`, { email });
  }

  exchangeCode(code: string, redirectUri: string): Observable<Record<string, unknown>> {
    return this.http.post<Record<string, unknown>>(`${environment.apiUrl}/auth/token/`, {
      code,
      redirect_uri: redirectUri,
    });
  }

  refreshToken(refreshToken: string): Observable<Record<string, unknown>> {
    return this.http.post<Record<string, unknown>>(`${environment.apiUrl}/auth/refresh/`, {
      refresh_token: refreshToken,
    });
  }

  getAdminRegistrations(): Observable<AdminRegistrationDto[]> {
    return this.http.get<AdminRegistrationDto[]>(`${environment.apiUrl}/admin/registration-requests/`);
  }

  superApprove(publicId: string, organisme?: SuperApproveOrganisme): Observable<unknown> {
    return this.http.post(
      `${environment.apiUrl}/admin/registration-requests/${publicId}/super-approve/`,
      organisme || {}
    );
  }

  getOrganismes(): Observable<OrganismeRefDto[]> {
    return this.http.get<OrganismeRefDto[]>(`${environment.apiUrl}/organismes/`);
  }

  /** Ajoute au référentiel (bib_organismes puis plateforme) un organisme qui n'y est pas. */
  createOrganisme(
    nomOrganisme: string
  ): Observable<{ organisme: OrganismeRefDto; statut: 'cree' | 'adopte' | 'existant' }> {
    return this.http.post<{ organisme: OrganismeRefDto; statut: 'cree' | 'adopte' | 'existant' }>(
      `${environment.apiUrl}/admin/organismes/`,
      { nom_organisme: nomOrganisme }
    );
  }

  setUserOrganisme(userSub: string, idOrganisme: number): Observable<{ organisme: OrganismeRefDto }> {
    return this.http.put<{ organisme: OrganismeRefDto }>(
      `${environment.apiUrl}/admin/users/${encodeURIComponent(userSub)}/organisme/`,
      { id_organisme: idOrganisme }
    );
  }

  superReject(publicId: string, note?: string): Observable<unknown> {
    return this.http.post(`${environment.apiUrl}/admin/registration-requests/${publicId}/super-reject/`, { note });
  }

  getPendingItems(): Observable<
    {
      kind: string;
      item_id: number;
      application: ApplicationDto;
      registration_public_id?: string;
      request_public_id?: string;
      applicant_email: string;
      applicant_first_name?: string;
      applicant_last_name?: string;
      request_justification?: string;
    }[]
  > {
    return this.http.get<
      {
        kind: string;
        item_id: number;
        application: ApplicationDto;
        registration_public_id?: string;
        request_public_id?: string;
        applicant_email: string;
        applicant_first_name?: string;
        applicant_last_name?: string;
        request_justification?: string;
      }[]
    >(`${environment.apiUrl}/admin/pending-items/`);
  }

  getMyValidationApplications(): Observable<ApplicationDto[]> {
    return this.http.get<ApplicationDto[]>(`${environment.apiUrl}/admin/my-validation-applications/`);
  }

  searchKeycloakUsers(query: string): Observable<KeycloakUserSuggestionDto[]> {
    return this.http.get<KeycloakUserSuggestionDto[]>(
      `${environment.apiUrl}/admin/keycloak-users-search/?q=${encodeURIComponent(query)}`
    );
  }

  getUserApplicationAccess(userSub: string): Observable<UserApplicationAccessDto> {
    return this.http.get<UserApplicationAccessDto>(
      `${environment.apiUrl}/admin/users/${encodeURIComponent(userSub)}/application-access/`
    );
  }

  updateUserApplicationAccess(userSub: string, access: Record<string, boolean>): Observable<UserApplicationAccessDto> {
    return this.http.put<UserApplicationAccessDto>(
      `${environment.apiUrl}/admin/users/${encodeURIComponent(userSub)}/application-access/`,
      { access }
    );
  }

  getApplicationAdmins(): Observable<ApplicationAdminsRowDto[]> {
    return this.http.get<ApplicationAdminsRowDto[]>(`${environment.apiUrl}/admin/application-admins/`);
  }

  getAdminApplicationCatalog(): Observable<ApplicationDto[]> {
    return this.http.get<ApplicationDto[]>(`${environment.apiUrl}/admin/catalog/applications/`);
  }

  refreshApplicationCatalogCounts(slug?: string): Observable<ApplicationDto | { applications: ApplicationDto[] }> {
    if (slug) {
      return this.http.post<ApplicationDto>(
        `${environment.apiUrl}/admin/catalog/applications/${encodeURIComponent(slug)}/refresh-counts/`,
        {}
      );
    }
    return this.http.post<{ applications: ApplicationDto[] }>(
      `${environment.apiUrl}/admin/catalog/applications/refresh-counts/`,
      {}
    );
  }

  createAdminApplication(payload: ApplicationCatalogInput): Observable<ApplicationDto> {
    return this.http.post<ApplicationDto>(`${environment.apiUrl}/admin/catalog/applications/`, payload);
  }

  updateAdminApplication(slug: string, payload: Partial<ApplicationCatalogInput>): Observable<ApplicationDto> {
    return this.http.patch<ApplicationDto>(
      `${environment.apiUrl}/admin/catalog/applications/${encodeURIComponent(slug)}/`,
      payload
    );
  }

  uploadAdminApplicationImage(slug: string, file: File): Observable<ApplicationDto> {
    const formData = new FormData();
    formData.append('image', file);
    return this.http.post<ApplicationDto>(
      `${environment.apiUrl}/admin/catalog/applications/${encodeURIComponent(slug)}/image/`,
      formData
    );
  }

  deleteAdminApplicationImage(slug: string): Observable<ApplicationDto> {
    return this.http.delete<ApplicationDto>(
      `${environment.apiUrl}/admin/catalog/applications/${encodeURIComponent(slug)}/image/`
    );
  }

  getApplicationDualMembers(slug: string): Observable<ApplicationDualMembersDto> {
    return this.http.get<ApplicationDualMembersDto>(
      `${environment.apiUrl}/admin/catalog/applications/${encodeURIComponent(slug)}/members/dual/`
    );
  }

  getApplicationMembers(
    slug: string,
    params?: { side?: 'members' | 'available'; q?: string; page?: number; page_size?: number }
  ): Observable<ApplicationMembersPageDto> {
    const search = new URLSearchParams();
    if (params?.side) {
      search.set('side', params.side);
    }
    if (params?.q) {
      search.set('q', params.q);
    }
    if (params?.page) {
      search.set('page', String(params.page));
    }
    if (params?.page_size) {
      search.set('page_size', String(params.page_size));
    }
    const qs = search.toString();
    return this.http.get<ApplicationMembersPageDto>(
      `${environment.apiUrl}/admin/catalog/applications/${encodeURIComponent(slug)}/members/${qs ? `?${qs}` : ''}`
    );
  }

  addApplicationMembers(slug: string, keycloakSubs: string[]): Observable<{ ok: boolean; count: number }> {
    return this.http.post<{ ok: boolean; count: number }>(
      `${environment.apiUrl}/admin/catalog/applications/${encodeURIComponent(slug)}/members/`,
      { keycloak_subs: keycloakSubs }
    );
  }

  removeApplicationMembers(slug: string, keycloakSubs: string[]): Observable<{ ok: boolean; count: number }> {
    return this.http.post<{ ok: boolean; count: number }>(
      `${environment.apiUrl}/admin/catalog/applications/${encodeURIComponent(slug)}/members/remove/`,
      { keycloak_subs: keycloakSubs }
    );
  }

  addApplicationMember(slug: string, keycloakSub: string): Observable<{ ok: boolean }> {
    return this.addApplicationMembers(slug, [keycloakSub]);
  }

  removeApplicationMember(slug: string, userSub: string): Observable<void> {
    return this.removeApplicationMembers(slug, [userSub]) as unknown as Observable<void>;
  }

  assignApplicationAdmin(applicationSlug: string, payload: { email?: string; keycloak_sub?: string }): Observable<unknown> {
    return this.http.post(`${environment.apiUrl}/admin/applications/${applicationSlug}/admins/`, payload);
  }

  getCatalogApplicationAdmins(slug: string): Observable<ApplicationAdminUserDto[]> {
    return this.http.get<ApplicationAdminUserDto[]>(
      `${environment.apiUrl}/admin/catalog/applications/${encodeURIComponent(slug)}/admins/`
    );
  }

  syncCatalogApplicationAdmins(slug: string, keycloakSubs: string[]): Observable<{ admins: ApplicationAdminUserDto[] }> {
    return this.http.put<{ admins: ApplicationAdminUserDto[] }>(
      `${environment.apiUrl}/admin/catalog/applications/${encodeURIComponent(slug)}/admins/`,
      { keycloak_subs: keycloakSubs }
    );
  }

  removeApplicationAdmin(applicationSlug: string, userSub: string): Observable<unknown> {
    return this.http.delete(`${environment.apiUrl}/admin/applications/${applicationSlug}/admins/${userSub}/`);
  }

  getAdminReserveMemberRemovalRequests(): Observable<AdminReserveMemberRemovalRequestDto[]> {
    return this.http.get<AdminReserveMemberRemovalRequestDto[]>(`${environment.apiUrl}/admin/reserve-member-removal-requests/`);
  }

  decideAdminReserveMemberRemovalRequest(reqId: number, approve: boolean, note?: string): Observable<unknown> {
    const d = approve ? 'approve' : 'reject';
    return this.http.post(`${environment.apiUrl}/admin/reserve-member-removal-requests/${reqId}/${d}/`, { note });
  }

  getAdminReserveReferentRequests(): Observable<AdminReserveReferentRequestDto[]> {
    return this.http.get<AdminReserveReferentRequestDto[]>(`${environment.apiUrl}/admin/reserve-referent-requests/`);
  }

  decideAdminReserveReferentRequest(reqId: number, approve: boolean, note?: string): Observable<unknown> {
    const d = approve ? 'approve' : 'reject';
    return this.http.post(`${environment.apiUrl}/admin/reserve-referent-requests/${reqId}/${d}/`, { note });
  }

  decideRegistrationItem(itemId: number, approve: boolean, note?: string): Observable<unknown> {
    const d = approve ? 'approve' : 'reject';
    return this.http.post(`${environment.apiUrl}/admin/registration-items/${itemId}/${d}/`, { note });
  }

  decideAdditionalItem(itemId: number, approve: boolean, note?: string): Observable<unknown> {
    const d = approve ? 'approve' : 'reject';
    return this.http.post(`${environment.apiUrl}/admin/additional-items/${itemId}/${d}/`, { note });
  }

  requestAdditionalAccess(slugs: string[], remarks: string): Observable<unknown> {
    return this.http.post(`${environment.apiUrl}/me/additional-access/`, {
      application_slugs: slugs,
      remarks,
    });
  }

  getNotifications(): Observable<NotificationDto[]> {
    return this.http.get<NotificationDto[]>(`${environment.apiUrl}/notifications/`);
  }

  getUnreadNotificationCount(): Observable<{ count: number }> {
    return this.http.get<{ count: number }>(`${environment.apiUrl}/notifications/unread-count/`);
  }

  markNotificationRead(id: number): Observable<unknown> {
    return this.http.patch(`${environment.apiUrl}/notifications/${id}/mark-read/`, {});
  }

  deleteReadNotifications(): Observable<{ deleted: number }> {
    return this.http.post<{ deleted: number }>(`${environment.apiUrl}/notifications/delete-read/`, {});
  }
}
