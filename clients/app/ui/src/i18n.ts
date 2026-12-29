import { computed, ref } from 'vue'
import en from '../../locales/en.json'
import hi from '../../locales/hi.json'
import nl from '../../locales/nl.json'
import ta from '../../locales/ta.json'
import type { Lang, Said, SaidPart } from './types'

export const tables: Record<Lang, Record<string, string>> = { en, nl, hi, ta }

/** Dutch only for `nl`, `nl-NL`, `nl_BE`; everything else is English. Hindi and
 *  Tamil are used only when picked: no native speaker has checked them yet. */
export function langFromLocale(locale: string | undefined | null): Lang {
  const primary = (locale ?? '').split(/[-_.@]/)[0]?.toLowerCase()
  return primary === 'nl' ? 'nl' : 'en'
}

export const lang = ref<Lang>(langFromLocale(typeof navigator === 'undefined' ? '' : navigator.language))

export function translate(l: Lang, key: string): string {
  return tables[l][key] ?? tables.en[key] ?? key
}

export const t = (key: string): string => translate(lang.value, key)
export const language = computed(() => lang.value)

export function setLang(l: Lang): void {
  lang.value = l
  if (typeof document !== 'undefined') document.documentElement.lang = l
}

/** A window that is not the main one: the picked language, else the system's,
 *  and any later pick. Returns what stops it. */
export async function followLang(api: { boot: (locale: string) => Promise<{ lang?: Lang } | null>; onLanguage: (f: (l: Lang) => void) => Promise<() => void> }) {
  const stop = await api.onLanguage(setLang)
  setLang((await api.boot(navigator.language).catch(() => null))?.lang ?? langFromLocale(navigator.language))
  return stop
}

/** What the brain says, in the picked language; else its own English text. */
export function said(text: string, say?: Said | null): string {
  const known = say && lang.value !== 'en' ? tables[lang.value][say.key] : undefined
  if (!known || !say) return text
  let whole = true
  const out = known.replace(/\{(\w+)\}/g, (_, k: string) => {
    whole &&= Object.hasOwn(say.with, k)
    return say.with[k] ?? ''
  })
  return whole ? out : text
}

/** The action of a question, sentence by sentence. */
export const saidAll = (text: string, parts?: SaidPart[] | null): string =>
  parts?.length && lang.value !== 'en' ? parts.map((p) => said(p.text, p.say).replace(/[.।]$/, '')).join('. ') : text

/** `{s}`-style placeholders. */
export function format(key: string, vars: Record<string, string | number>): string {
  return t(key).replace(/\{(\w+)\}/g, (m, k: string) => (k in vars ? String(vars[k]) : m))
}
