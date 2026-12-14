import React, { useState, useEffect, useCallback, useMemo } from 'react';
import {
  Shield,
  Link2,
  Database,
  FolderTree,
  Bell,
  MessageSquareQuote,
  FileText,
  AlertTriangle,
  Cpu,
  ClipboardCheck,
  BarChart3,
  Layers,
  Tag,
  Bookmark,
  Building2,
  Images,
  Phone,
  LayoutDashboard,
  BookOpen,
} from 'lucide-react';
import { GenericTableManager } from '../components/common/GenericTableManager';
import { api } from '../api/axiosClient';

const SECTION_OPTIONS = [
  { value: 'commander', label: 'דבר המפקד' },
  { value: 'moreshet', label: 'מורשת' },
  { value: 'torah', label: 'תורה' },
  { value: 'hadracha', label: 'הדרכה' },
  { value: 'maarachot', label: 'מערכות' },
  { value: 'segal', label: 'סגל' },
  { value: 'tachkirim', label: 'תחקירים ולמידה' },
  { value: 'tacharut', label: 'ליגת המשא״ן' },
  { value: 'contact', label: 'צור קשר' },
];

function resolveAccess(profile) {
  const roles = Array.isArray(profile?.roles) ? profile.roles : [];
  if (profile?.is_admin === true && roles.includes('admin')) return 'admin';
  if (profile?.can_edit_content === true && roles.includes('editor')) return 'editor';
  return roles.includes('read_only') ? 'reader' : 'denied';
}

export const AdminPage = () => {
  const [access, setAccess] = useState('checking');
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    api.auth.getFullInfo()
      .then((profile) => {
        if (active) setAccess(resolveAccess(profile));
      })
      .catch(() => {
        if (active) setAccess('error');
      });
    return () => { active = false; };
  }, [attempt]);

  if (access === 'checking' || access === 'error' || access === 'denied') {
    const checking = access === 'checking';
    return (
      <section dir="rtl" className="bg-white p-5 rounded-2xl text-center">
        <p role={checking ? 'status' : 'alert'}>
          {checking ? 'בודק הרשאות…' : access === 'denied'
            ? 'לחשבון הזה אין הרשאה לניהול תוכן.'
            : 'לא ניתן לבדוק את הרשאות החשבון.'}
        </p>
        {!checking && (
          <button
            type="button"
            className="mt-3 px-4 py-2 rounded-lg bg-[#0f1c3c] text-white"
            onClick={() => {
              setAccess('checking');
              setAttempt((value) => value + 1);
            }}
          >
            נסה שוב
          </button>
        )}
      </section>
    );
  }

  return <ContentPanel isAdmin={access === 'admin'} mayEdit={access !== 'reader'} />;
};

const ContentPanel = ({ isAdmin, mayEdit }) => {
  const [activeTab, setActiveTab] = useState('management'); // 'management' | 'lookups'
  const [selectedManagementEntity, setSelectedManagementEntity] = useState(isAdmin ? 'auth' : 'updates');
  const [selectedLookupEntity, setSelectedLookupEntity] = useState('categories');

  const [lookups, setLookups] = useState({
    roles: [],
    categories: [],
    subjects: [],
    domains: [],
    documentTypes: [],
    referenceTypes: [],
    unitNames: [],
    documents: [],
    gallerySubjects: [],
  });

  const [counts, setCounts] = useState({});

  const loadAllLookupsAndCounts = useCallback(async () => {
    try {
      const [
        roles,
        categories,
        subjects,
        domains,
        documentTypes,
        referenceTypes,
        units,
        documents,
        auth,
        links,
        updates,
        commanderMessage,
        references,
        systemVersions,
        assessments,
        leagueScores,
        segalDashboards,
        galleryImages,
        gallerySubjects,
        moreshetArticles,
        contacts,
        docsTorah,
        docsHadracha,
        docsSegal,
        docsTachkirim,
      ] = await Promise.all([
        isAdmin ? api.crud.list('role').catch(() => []) : [],
        api.crud.list('categories').catch(() => []),
        api.crud.list('subjects').catch(() => []),
        api.crud.list('domains').catch(() => []),
        api.crud.list('document_types').catch(() => []),
        api.crud.list('reference_types').catch(() => []),
        api.crud.list('units').catch(() => []),
        api.crud.list('documents').catch(() => []),
        isAdmin ? api.crud.list('auth').catch(() => []) : [],
        api.crud.list('links').catch(() => []),
        api.crud.list('updates').catch(() => []),
        api.crud.list('commander_message').catch(() => []),
        api.crud.list('references').catch(() => []),
        api.crud.list('system_versions').catch(() => []),
        api.crud.list('assessments').catch(() => []),
        api.crud.list('league_scores').catch(() => []),
        api.crud.list('segal_dashboards').catch(() => []),
        api.crud.list('gallery_images').catch(() => []),
        api.crud.list('gallery_subjects').catch(() => []),
        api.crud.list('moreshet_articles').catch(() => []),
        api.crud.list('contact').catch(() => []),
        api.crud.list('documents_torah').catch(() => []),
        api.crud.list('documents_hadracha').catch(() => []),
        api.crud.list('documents_segal').catch(() => []),
        api.crud.list('documents_tachkirim').catch(() => []),
      ]);

      setLookups({
        roles: (roles || []).map((r) => ({ value: r.uuid, label: r.role })),
        categories: (categories || []).map((c) => ({ value: c.uuid, label: c.title })),
        subjects: (subjects || []).map((s) => ({ value: s.uuid, label: s.title })),
        domains: (domains || []).map((d) => ({ value: d.uuid, label: d.title })),
        documentTypes: (documentTypes || []).map((dt) => ({ value: dt.uuid, label: dt.title })),
        referenceTypes: (referenceTypes || []).map((rt) => ({ value: rt.uuid, label: rt.title })),
        unitNames: (units || []).map((u) => ({ value: u.uuid, label: u.unit })),
        documents: (documents || []).map((d) => ({ value: d.uuid, label: d.title })),
        gallerySubjects: (gallerySubjects || []).map((s) => ({ value: s.uuid, label: s.title })),
      });

      setCounts({
        auth: (auth || []).length,
        links: (links || []).length,
        updates: (updates || []).length,
        commander_message: (commanderMessage || []).length,
        documents: (documents || []).length,
        documents_torah: (docsTorah || []).length,
        documents_hadracha: (docsHadracha || []).length,
        documents_segal: (docsSegal || []).length,
        documents_tachkirim: (docsTachkirim || []).length,
        references: (references || []).length,
        system_versions: (systemVersions || []).length,
        assessments: (assessments || []).length,
        league_scores: (leagueScores || []).length,
        segal_dashboards: (segalDashboards || []).length,
        gallery_images: (galleryImages || []).length,
        moreshet_articles: (moreshetArticles || []).length,
        contact: (contacts || []).length,
        categories: (categories || []).length,
        subjects: (subjects || []).length,
        domains: (domains || []).length,
        document_types: (documentTypes || []).length,
        reference_types: (referenceTypes || []).length,
        units: (units || []).length,
        gallery_subjects: (gallerySubjects || []).length,
      });
    } catch (e) {
      console.error('Failed loading admin lookups', e);
    }
  }, [isAdmin]);

  useEffect(() => {
    loadAllLookupsAndCounts();
  }, [loadAllLookupsAndCounts]);

  const managementConfigs = useMemo(
    () => [
      {
        entity: 'auth',
        label: 'הרשאות',
        title: 'ניהול הרשאות משתמשים',
        subtitle: 'שיוך משתמשים לתפקידי המערכת',
        icon: <Shield className="w-4 h-4 text-[#0f1c3c]" />,
        columns: [
          { key: 'username', label: 'שם משתמש', required: true },
          {
            key: 'role_uuid',
            label: 'תפקיד משויך',
            type: 'select',
            options: lookups.roles,
            required: true,
          },
        ],
      },
      {
        entity: 'links',
        label: 'לינקים למערכות',
        title: 'ניהול לינקים לפלטפורמות ומערכות',
        subtitle: 'ניהול הקישורים המהירים המוצגים במסך הראשי ובסנני המערכות',
        icon: <Link2 className="w-4 h-4 text-[#0f1c3c]" />,
        columns: [
          { key: 'title', label: 'שם המערכת', required: true },
          {
            key: 'file_path',
            label: 'תמונת מערכת',
            type: 'image',
            accept: 'image/*',
          },
          {
            key: 'order_',
            label: 'מיקום',
            type: 'number',
            min: 1,
            step: '1',
            defaultValue: 1,
            required: true,
          },
          { key: 'link', label: 'כתובת קישור (URL)', type: 'url', required: true },
          { key: 'description', label: 'תיאור קצר', hideInTable: true },
          { key: 'active', label: 'סטטוס', type: 'boolean', defaultValue: true },
        ],
      },
      {
        entity: 'updates',
        label: 'עדכונים והתראות',
        title: 'ניהול עדכונים והתראות',
        subtitle: 'פרסום עדכונים שיוצגו בלוח ההתראות לפי ההקשר וטווח הזמן',
        icon: <Bell className="w-4 h-4 text-[#0f1c3c]" />,
        columns: [
          { key: 'title', label: 'כותרת העדכון', required: true },
          {
            key: 'section_key',
            label: 'נושא',
            type: 'select',
            options: SECTION_OPTIONS,
            required: true,
          },
          {
            key: 'category_uuid',
            label: 'קטגוריה',
            type: 'select',
            options: lookups.categories,
          },
          {
            key: 'subject_uuid',
            label: 'תחום',
            type: 'select',
            options: lookups.subjects,
            hideInTable: true,
          },
          {
            key: 'active_from',
            label: 'תאריך ושעת התחלה',
            type: 'datetime',
            durationEndKey: 'active_until',
          },
          {
            key: 'active_until',
            label: 'תאריך ושעת סיום',
            type: 'datetime',
          },
          {
            key: 'description',
            label: 'תוכן העדכון',
            type: 'textarea',
            required: true,
            hideInTable: true,
          },
        ],
      },
      {
        entity: 'commander_message',
        label: 'דבר המפקד',
        title: 'ניהול דבר המפקד',
        subtitle: 'עריכת איגרות ומסרי קמש״ר ורח״ט הנפגעים (נגזר אוטומטית לדף הבית ולעמוד האיגרות)',
        icon: <MessageSquareQuote className="w-4 h-4 text-[#0f1c3c]" />,
        columns: [
          { key: 'title', label: 'כותרת האיגרת', required: true },
          { key: 'badge', label: 'תגית / סיווג' },
          { key: 'author', label: 'שם החותם / מפקד', required: true },
          { key: 'letter_date', label: 'תאריך פרסום', type: 'date', required: true },
          { key: 'quote', label: 'ציטוט מוביל למסך הבית', type: 'textarea', hideInTable: true },
          { key: 'description', label: 'תוכן האיגרת המלא', type: 'textarea', required: true, hideInTable: true },
          { key: 'file_path', label: 'קובץ / תמונה מצורפת', type: 'file', hideInTable: true },
        ],
      },
      {
        entity: 'documents_torah',
        label: 'מסמכי תורה',
        title: 'ניהול מסמכי התורה החילית',
        subtitle: 'העלאה וניהול מסמכים תורתיים המוצגים במסך התורה החילית',
        icon: <BookOpen className="w-4 h-4 text-[#0f1c3c]" />,
        columns: [
          { key: 'title', label: 'שם המסמך', required: true },
          {
            key: 'document_type_uuid',
            label: 'סוג מסמך',
            type: 'select',
            options: lookups.documentTypes,
            required: true,
          },
          {
            key: 'domain_uuids',
            label: 'עולמות תוכן',
            type: 'multiselect',
            options: lookups.domains,
          },
          {
            key: 'subject_uuids',
            label: 'תחומים',
            type: 'multiselect',
            options: lookups.subjects,
          },
          { key: 'document_date', label: 'תאריך', type: 'date' },
          { key: 'active', label: 'פעיל', type: 'boolean', defaultValue: true },
          { key: 'file_path', label: 'קובץ מצורף', type: 'file', hideInTable: true },
          { key: 'description', label: 'תיאור המסמך', type: 'textarea', hideInTable: true },
        ],
      },
      {
        entity: 'documents_hadracha',
        label: 'מסמכי הדרכה',
        title: 'ניהול ערכות הדרכה והטמעה',
        subtitle: 'העלאה וניהול מסמכים וערכות הדרכה המוצגים במסך הדרכה והטמעה',
        icon: <FileText className="w-4 h-4 text-[#0f1c3c]" />,
        columns: [
          { key: 'title', label: 'שם המסמך / הערכה', required: true },
          {
            key: 'document_type_uuid',
            label: 'סוג מסמך',
            type: 'select',
            options: lookups.documentTypes,
            required: true,
          },
          {
            key: 'domain_uuids',
            label: 'עולמות תוכן',
            type: 'multiselect',
            options: lookups.domains,
          },
          {
            key: 'subject_uuids',
            label: 'תחומים',
            type: 'multiselect',
            options: lookups.subjects,
          },
          { key: 'document_date', label: 'תאריך', type: 'date' },
          { key: 'active', label: 'פעיל', type: 'boolean', defaultValue: true },
          { key: 'file_path', label: 'קובץ מצורף', type: 'file', hideInTable: true },
          { key: 'description', label: 'תיאור המסמך', type: 'textarea', hideInTable: true },
        ],
      },
      {
        entity: 'documents_segal',
        label: 'פקודות סגל',
        title: 'ניהול פקודות והנחיות סגל',
        subtitle: 'העלאה וניהול פקודות סגל רשמיות המוצגות במסך סגל',
        icon: <FileText className="w-4 h-4 text-[#0f1c3c]" />,
        columns: [
          { key: 'title', label: 'שם הפקודה / המסמך', required: true },
          {
            key: 'document_type_uuid',
            label: 'סוג מסמך',
            type: 'select',
            options: lookups.documentTypes,
            required: true,
          },
          {
            key: 'domain_uuids',
            label: 'עולמות תוכן',
            type: 'multiselect',
            options: lookups.domains,
          },
          {
            key: 'subject_uuids',
            label: 'תחומים',
            type: 'multiselect',
            options: lookups.subjects,
          },
          { key: 'document_date', label: 'תאריך', type: 'date' },
          { key: 'active', label: 'פעיל', type: 'boolean', defaultValue: true },
          { key: 'file_path', label: 'קובץ מצורף', type: 'file', hideInTable: true },
          { key: 'description', label: 'תיאור הפקודה', type: 'textarea', hideInTable: true },
        ],
      },
      {
        entity: 'documents_tachkirim',
        label: 'מסמכי תחקירים',
        title: 'ניהול תחקירים ולמידה',
        subtitle: 'העלאה וניהול מסמכי לקחים ותחקירים המוצגים במסך תחקירים ולמידה',
        icon: <FileText className="w-4 h-4 text-[#0f1c3c]" />,
        columns: [
          { key: 'title', label: 'שם התחקיר / הלקח', required: true },
          {
            key: 'document_type_uuid',
            label: 'סוג מסמך',
            type: 'select',
            options: lookups.documentTypes,
            required: true,
          },
          {
            key: 'domain_uuids',
            label: 'עולמות תוכן',
            type: 'multiselect',
            options: lookups.domains,
          },
          {
            key: 'subject_uuids',
            label: 'תחומים',
            type: 'multiselect',
            options: lookups.subjects,
          },
          { key: 'document_date', label: 'תאריך', type: 'date' },
          { key: 'active', label: 'פעיל', type: 'boolean', defaultValue: true },
          { key: 'file_path', label: 'קובץ מצורף', type: 'file', hideInTable: true },
          { key: 'description', label: 'תיאור התחקיר', type: 'textarea', hideInTable: true },
        ],
      },
      {
        entity: 'references',
        label: 'אסמכתאות',
        title: 'ניהול אסמכתאות, תקלות והשבתות',
        subtitle: 'ניהול הודעות השבתה, תקלות מערכתיות והקלות תורתיות',
        icon: <AlertTriangle className="w-4 h-4 text-[#0f1c3c]" />,
        columns: [
          { key: 'title', label: 'כותרת האסמכתא', required: true },
          {
            key: 'reference_type_uuid',
            label: 'סוג אסמכתא',
            type: 'select',
            options: lookups.referenceTypes,
            required: true,
          },
          {
            key: 'domain_uuids',
            label: 'עולמות תוכן',
            type: 'multiselect',
            options: lookups.domains,
          },
          {
            key: 'subject_uuids',
            label: 'תחומים',
            type: 'multiselect',
            options: lookups.subjects,
            hideInTable: true,
          },
          { key: 'start_date', label: 'תאריך ושעת התחלה', type: 'datetime' },
          { key: 'end_date', label: 'תאריך ושעת סיום', type: 'datetime' },
          {
            key: 'description',
            label: 'פירוט והנחיות',
            type: 'textarea',
            required: true,
            hideInTable: true,
          },
        ],
      },
      {
        entity: 'system_versions',
        label: 'גרסאות מערכת',
        title: 'ניהול גרסאות מערכת',
        subtitle: 'תיעוד שחרורי גרסאות, תכולות, קבצי גרסה, עולמות תוכן ותחומים משויכים',
        icon: <Cpu className="w-4 h-4 text-[#0f1c3c]" />,
        columns: [
          { key: 'title', label: 'שם המערכת והגרסה', required: true },
          {
            key: 'domain_uuids',
            label: 'עולמות תוכן',
            type: 'multiselect',
            options: lookups.domains,
          },
          {
            key: 'subject_uuids',
            label: 'תחומים משויכים',
            type: 'multiselect',
            options: lookups.subjects,
          },
          { key: 'version_date', label: 'תאריך גרסה', type: 'date', required: true },
          { key: 'file_path', label: 'קובץ מצורף', type: 'file' },
          { key: 'description', label: 'תכולות הגרסה', type: 'textarea', required: true, hideInTable: true },
        ],
      },
      {
        entity: 'assessments',
        label: 'ביקורות',
        title: 'ניהול ביקורות כשירות (ביקורת אכ״א)',
        subtitle: 'ריכוז ביקורות יחידה, תוצאות סיווג וממצאים',
        icon: <ClipboardCheck className="w-4 h-4 text-[#0f1c3c]" />,
        columns: [
          { key: 'title', label: 'כותרת הביקורת', required: true },
          {
            key: 'unit_uuid',
            label: 'יחידה',
            type: 'select',
            options: lookups.unitNames,
            required: true,
          },
          {
            key: 'status',
            label: 'תוצאת ביקורת',
            type: 'select',
            options: [
              { value: 'ביקורת לחיוב', label: 'ביקורת לחיוב' },
              { value: 'ביקורת תקינה', label: 'ביקורת תקינה' },
              { value: 'ביקורת לשלילה', label: 'ביקורת לשלילה' },
            ],
            required: true,
          },
          { key: 'assessment_date', label: 'תאריך ביקורת', type: 'date', required: true },
          { key: 'file_path', label: 'קובץ ביקורת', type: 'file' },
          { key: 'description', label: 'ממצאים עיקריים', type: 'textarea', hideInTable: true },
        ],
      },
      {
        entity: 'league_scores',
        label: 'ציוני מדדי משא״ן',
        title: 'ניהול ציוני מדדי משא״ן (ליגת המשא״ן)',
        subtitle: 'ניהול והזנת ציוני יחידות המסונכרנים אוטומטית עם גרף העמודות בליגת המשא״ן',
        icon: <BarChart3 className="w-4 h-4 text-[#0f1c3c]" />,
        columns: [
          { key: 'pkd', label: 'פיקוד', required: true },
          { key: 'ugd', label: 'אוגדה' },
          { key: 'htv', label: 'חטיבה' },
          { key: 'unit', label: 'יחידה', required: true },
          { key: 'score_date', label: 'תאריך', type: 'date', required: true },
          { key: 'score', label: 'ציון', type: 'number', min: 0, max: 100, step: '0.1', required: true },
        ],
      },
      {
        entity: 'segal_dashboards',
        label: 'דש״בים סגל',
        title: 'ניהול דש״בים וגאנטים לסגל',
        subtitle: 'העלאה וניהול של גאנטים ותמונות דש״ב לפורטל הסגל החילי',
        icon: <LayoutDashboard className="w-4 h-4 text-[#0f1c3c]" />,
        columns: [
          { key: 'title', label: 'כותרת הדש״ב', required: true },
          { key: 'description', label: 'תיאור קצר' },
          {
            key: 'file_path',
            label: 'תמונת גאנט / מסמך',
            type: 'image',
            accept: 'image/*,.pdf',
            required: true,
          },
          { key: 'order_', label: 'סדר הצגה', type: 'number', min: 1, defaultValue: 1 },
          { key: 'active', label: 'סטטוס', type: 'boolean', defaultValue: true },
        ],
      },
      {
        entity: 'contact',
        label: 'ערוצי קשר (360)',
        title: 'ניהול ערוצי צור קשר',
        subtitle: 'הגדרת פריטי הקשר, לחיצות, פתיחת מייל ופרטי התקשרות',
        icon: <Phone className="w-4 h-4 text-[#0f1c3c]" />,
        columns: [
          { key: 'title', label: 'כותרת', required: true },
          { key: 'subtitle', label: 'תת-כותרת / מספר / פירוט' },
          { key: 'category', label: 'מזהה ייחודי (whatsapp / monitor / email / וכו׳)', required: true },
          { key: 'email', label: 'כתובת דוא״ל' },
          { key: 'phone_number', label: 'מספר טלפון' },
          { key: 'clickable', label: 'לחיץ למשתמש', type: 'boolean', defaultValue: false },
          { key: 'link_url', label: 'קישור ייעודי (URL או mailto:)' },
          { key: 'active', label: 'פעיל', type: 'boolean', defaultValue: true },
        ],
      },
      {
        entity: 'gallery_images',
        label: 'תמונות גלריה',
        title: 'ניהול גלריית תמונות החיל',
        subtitle: 'העלאת תמונות הווי ואירועים עם שיוך לנושא חובה ותיאור',
        icon: <Images className="w-4 h-4 text-[#0f1c3c]" />,
        columns: [
          { key: 'title', label: 'כותרת התמונה' },
          { key: 'description', label: 'תיאור התמונה' },
          {
            key: 'gallery_subject_uuid',
            label: 'נושא התמונה (חובה)',
            type: 'select',
            options: lookups.gallerySubjects,
            required: true,
          },
          {
            key: 'file_path',
            label: 'קובץ תמונה',
            type: 'image',
            accept: 'image/*',
            required: true,
          },
          { key: 'order_', label: 'סדר הצגה', type: 'number', min: 1, defaultValue: 1 },
          { key: 'active', label: 'פעיל', type: 'boolean', defaultValue: true },
        ],
      },
      {
        entity: 'moreshet_articles',
        label: 'כתבות מורשת',
        title: 'ניהול עיתון וכתבות מורשת',
        subtitle: 'הזנת כתבות עיתון, תמונות ארכיון, תקופות היסטוריות וטקסט מלא',
        icon: <BookOpen className="w-4 h-4 text-[#0f1c3c]" />,
        columns: [
          { key: 'title', label: 'כותרת ראשית', required: true },
          { key: 'kicker', label: 'כותרת עליונה (Kicker)' },
          { key: 'period', label: 'מזהה תקופה (iron_swords / yom_kippur / foundation / transformation)' },
          { key: 'period_label', label: 'שם תקופה בעברית' },
          { key: 'date', label: 'תאריך / שנה' },
          { key: 'deck', label: 'כותרת משנה (Deck)' },
          { key: 'description', label: 'תקציר קצר', type: 'textarea' },
          { key: 'full_content', label: 'תוכן מלא של הכתבה', type: 'textarea' },
          {
            key: 'file_path',
            label: 'תמונת ארכיון',
            type: 'image',
            accept: 'image/*',
          },
          { key: 'image_caption', label: 'כיתוב תמונה' },
          { key: 'author', label: 'שם הכותב / ענף' },
          { key: 'read_time', label: 'זמן קריאה' },
          { key: 'active', label: 'פעיל', type: 'boolean', defaultValue: true },
        ],
      },
    ].filter((config) => isAdmin || config.entity !== 'auth'),
    [lookups, isAdmin]
  );

  const lookupConfigs = useMemo(
    () => [
      {
        entity: 'domains',
        label: 'עולמות תוכן',
        title: 'ניהול עולמות תוכן',
        subtitle: 'עולמות התוכן הראשיים בפורטל (סדיר, מילואים, ת״ש, נפגעים, משמעת)',
        icon: <Layers className="w-4 h-4 text-[#0f1c3c]" />,
        columns: [{ key: 'title', label: 'שם עולם התוכן', required: true }],
      },
      {
        entity: 'categories',
        label: 'קטגוריות',
        title: 'ניהול קטגוריות ראשיות',
        subtitle: 'קטגוריות תוכן לסיווג מסמכים, עדכונים וסוגי מסמכים',
        icon: <Database className="w-4 h-4 text-[#0f1c3c]" />,
        columns: [
          { key: 'title', label: 'שם הקטגוריה', required: true },
          { key: 'group_title', label: 'קבוצה ראשית', required: true },
        ],
      },
      {
        entity: 'subjects',
        label: 'תחומים',
        title: 'ניהול תחומים ותתי-נושאים',
        subtitle: 'תחומים מקצועיים לסינון מסמכים, אסמכתאות וגרסאות מערכת',
        icon: <FolderTree className="w-4 h-4 text-[#0f1c3c]" />,
        columns: [
          { key: 'title', label: 'שם התחום', required: true },
          { key: 'group_title', label: 'קבוצת שיוך', required: true },
        ],
      },
      {
        entity: 'document_types',
        label: 'סוגי מסמכים',
        title: 'ניהול סוגי מסמכים',
        subtitle: 'סוגי המסמכים המשויכים לקטגוריות השונות',
        icon: <Tag className="w-4 h-4 text-[#0f1c3c]" />,
        columns: [
          { key: 'title', label: 'שם סוג המסמך', required: true },
          {
            key: 'category_uuid',
            label: 'קטגוריה משויכת',
            type: 'select',
            options: lookups.categories,
            required: true,
          },
        ],
      },
      {
        entity: 'reference_types',
        label: 'סוגי אסמכתאות',
        title: 'ניהול סוגי אסמכתאות',
        subtitle: 'סיווג סוגי תקלות, השבתות והנחיות דחופות',
        icon: <Bookmark className="w-4 h-4 text-[#0f1c3c]" />,
        columns: [{ key: 'title', label: 'שם סוג האסמכתא', required: true }],
      },
      {
        entity: 'units',
        label: 'שיוך ארגוני',
        title: 'ניהול שיוך ארגוני ויחידות',
        subtitle: 'עץ היחידות ההיררכי: פיקוד, אוגדה, חטיבה ויחידה',
        icon: <Building2 className="w-4 h-4 text-[#0f1c3c]" />,
        columns: [
          { key: 'pkd', label: 'פיקוד', required: true },
          { key: 'ugd', label: 'אוגדה' },
          { key: 'htv', label: 'חטיבה' },
          { key: 'unit', label: 'יחידה', required: true },
        ],
      },
      {
        entity: 'gallery_subjects',
        label: 'נושאי גלריה',
        title: 'ניהול נושאי תמונות בגלריה',
        subtitle: 'קטגוריות ונושאים חובה לשיוך תמונות בגלריית ההווי',
        icon: <Tag className="w-4 h-4 text-[#0f1c3c]" />,
        columns: [
          { key: 'title', label: 'שם הנושא', required: true },
          { key: 'group_title', label: 'קבוצה ראשית' },
        ],
      },
    ],
    [lookups.categories]
  );

  const activeConfig =
    activeTab === 'management'
      ? managementConfigs.find((c) => c.entity === selectedManagementEntity) || managementConfigs[0]
      : lookupConfigs.find((c) => c.entity === selectedLookupEntity) || lookupConfigs[0];

  const currentSelectorList = activeTab === 'management' ? managementConfigs : lookupConfigs;
  const activeEntityKey =
    activeTab === 'management' ? selectedManagementEntity : selectedLookupEntity;
  const setActiveEntityKey =
    activeTab === 'management' ? setSelectedManagementEntity : setSelectedLookupEntity;

  return (
    <section className="view-screen active w-full min-h-[65vh] bg-white rounded-2xl shadow-sm border border-slate-200/80 p-5 sm:p-7 flex flex-col gap-5">
      {/* כותרת עמוד מנהלן + מעבר בין שני הטאבים הראשיים */}
      <div className="inner-page-header flex flex-wrap items-center justify-between gap-4 pb-4 border-b border-slate-200">
        <div>
          <h2 className="text-xl sm:text-2xl font-bold text-[#0f1c3c] flex items-center gap-2.5">
            <Shield className="w-6 h-6 text-[#c9a24a]" />
            <span>ניהול ומנהלן</span>
          </h2>
          <p className="text-sm text-slate-500 mt-1">
            {isAdmin ? 'ניהול תוכן, הרשאות, הודעות, מסמכים וטבלאות ערכים מרכזיות בפורטל'
              : mayEdit ? 'ניהול תוכן, הודעות, מסמכים וטבלאות ערכים בפורטל' : 'צפייה בתוכן הפורטל בלבד'}
          </p>
        </div>

        {/* טאבים ראשיים: ניהול | טבלאות ערכים */}
        <div className="flex items-center gap-2 bg-[#f4f7fb] border border-[#cad5e8] p-1.5 rounded-xl text-xs font-bold shadow-2xs">
          <button
            type="button"
            onClick={() => setActiveTab('management')}
            className={`px-4 py-2 rounded-lg transition-all cursor-pointer font-bold ${
              activeTab === 'management'
                ? 'bg-[#0f1c3c] text-[#e2c27a] border-2 border-[#c9a24a] shadow-xs'
                : 'bg-white hover:bg-[#EEF3FA] text-[#0f1c3c] border border-[#cad5e8] hover:border-[#c9a24a]'
            }`}
          >
            ניהול ({managementConfigs.length} טבלאות)
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('lookups')}
            className={`px-4 py-2 rounded-lg transition-all cursor-pointer font-bold ${
              activeTab === 'lookups'
                ? 'bg-[#0f1c3c] text-[#e2c27a] border-2 border-[#c9a24a] shadow-xs'
                : 'bg-white hover:bg-[#EEF3FA] text-[#0f1c3c] border border-[#cad5e8] hover:border-[#c9a24a]'
            }`}
          >
            טבלאות ערכים ({lookupConfigs.length} טבלאות)
          </button>
        </div>
      </div>

      {/* סרגל בחירת טבלה בתוך הטאב הפעיל */}
      <div className="flex flex-wrap gap-2 bg-[#fbfaf6] border border-[#e5dec9] rounded-2xl p-3">
        {currentSelectorList.map((cfg) => {
          const isSelected = cfg.entity === activeEntityKey;
          const count = counts[cfg.entity] ?? 0;
          return (
            <button
              key={cfg.entity}
              type="button"
              onClick={() => setActiveEntityKey(cfg.entity)}
              className={`flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-bold transition-all cursor-pointer border ${
                isSelected
                  ? 'bg-[#0f1c3c] text-[#e2c27a] border-[#c9a24a] shadow-xs'
                  : 'bg-white text-[#0f1c3c] border-slate-200 hover:border-[#c9a24a] hover:bg-slate-50'
              }`}
            >
              <span className={isSelected ? 'text-[#e2c27a]' : 'text-[#0f1c3c]'}>
                {React.cloneElement(cfg.icon, {
                  className: `w-3.5 h-3.5 ${isSelected ? 'text-[#e2c27a]' : 'text-[#c9a24a]'}`,
                })}
              </span>
              <span>{cfg.label}</span>
              <span
                className={`px-1.5 py-0.5 rounded-full text-[10px] font-black ${
                  isSelected
                    ? 'bg-[#c9a24a]/25 text-[#e2c27a]'
                    : 'bg-slate-100 text-slate-600'
                }`}
              >
                {count}
              </span>
            </button>
          );
        })}
      </div>

      {/* קומפוננטת הטבלה הגנרית עבור הטבלה שנבחרה */}
      <GenericTableManager
        entity={activeConfig.entity}
        title={activeConfig.title}
        subtitle={activeConfig.subtitle}
        icon={activeConfig.icon}
        columns={activeConfig.columns}
        canAdd={mayEdit}
        canEdit={mayEdit}
        canDelete={isAdmin}
        onItemChanged={loadAllLookupsAndCounts}
      />
    </section>
  );
};
