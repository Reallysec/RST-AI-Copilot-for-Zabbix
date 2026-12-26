// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useState } from 'react'
import { useLocation, useNavigate } from '@tanstack/react-router'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  AiSearchIcon, Alert02Icon, FileValidationIcon, LanguagesIcon, Loading03Icon, LogInIcon,
  MoonStarIcon, QrCodeIcon, Sun03Icon, ViewIcon, ViewOffSlashIcon,
} from '@hugeicons/core-free-icons'

import { fetchMe, login, LoginError } from '@/lib/auth'
import { feishuErrorFromUrl } from '@/lib/feishu'
import { setLang, useLang, useT } from '@/lib/i18n'
import { loginCopy } from '@/locales/login'
import { FEISHU_ERROR_KEY, feishuCopy } from '@/locales/feishu'
import { getThemeMode, resolvedTheme, setThemeMode } from '@/lib/theme'
import { Logo, ProductMark } from '@/components/Logo'
import { LoginBackdrop } from '@/components/auth/login-backdrop'
import { FeishuQrPanel } from '@/components/auth/feishu-qr-panel'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Button } from '@/components/ui/button'
import {
  Dialog, DialogContent, DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import { Field, FieldGroup, FieldLabel } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import {
  InputGroup, InputGroupAddon, InputGroupButton, InputGroupInput,
} from '@/components/ui/input-group'
import { Item, ItemContent, ItemDescription, ItemMedia, ItemTitle } from '@/components/ui/item'
import { Separator } from '@/components/ui/separator'

/*
 * 登录页：左边介绍产品，右边登录；窄屏只留登录。
 *
 * 飞书扫码只在 /api/me 说可用时出现，扫码面板占表单的位置。没有自助注册，忘记密码
 * 弹出说明。错误写在表单下面：这一页在 AppShell 之外，用不了全局提示。
 */


// Registered legal entity, one form per UI language. Not in the copy table: it is a name, not copy.
const COPYRIGHT_HOLDER = { zh: '安徽斯普朗克信息技术有限公司', en: 'Anhui Reallysec Information Technology Ltd.' } as const

const HIGHLIGHTS = [
  { icon: Alert02Icon, title: 'hlTriageTitle', desc: 'hlTriageDesc' },
  { icon: AiSearchIcon, title: 'hlInvestigateTitle', desc: 'hlInvestigateDesc' },
  { icon: FileValidationIcon, title: 'hlInspectTitle', desc: 'hlInspectDesc' },
] as const


function Sidebar() {
  const t = useT(loginCopy)
  return (
    <aside className="relative hidden overflow-hidden border-border/70 bg-muted/25 px-14 py-12 lg:flex lg:min-h-svh lg:border-r">
      <LoginBackdrop />

      <div className="relative z-10 flex min-h-full w-full flex-col justify-between gap-10">
        {/* The component, not public/wordmark.svg — the "RST" letters in it are
            filled with var(--t-fg), so they survive the dark theme. */}
        <Logo height={26} />

        <div className="flex max-w-md flex-col gap-8">
          <div className="flex flex-col gap-3">
            <h2 className="text-2xl leading-snug font-semibold tracking-tight text-balance">
              {t('sideHeadline')}
            </h2>
            <p className="text-sm text-muted-foreground">{t('sideLede')}</p>
          </div>
          <div className="flex flex-col gap-4">
            {HIGHLIGHTS.map((h) => (
              <Item key={h.title} className="items-start border-0 p-0">
                <ItemMedia variant="icon">
                  <HugeiconsIcon icon={h.icon} strokeWidth={2} aria-hidden="true" />
                </ItemMedia>
                <ItemContent className="gap-0.5">
                  <ItemTitle>{t(h.title)}</ItemTitle>
                  <ItemDescription>{t(h.desc)}</ItemDescription>
                </ItemContent>
              </Item>
            ))}
          </div>
        </div>

        {/* 与字标对称的占位，让中间的内容保持垂直居中。 */}
        <div aria-hidden="true" className="h-[26px]" />
      </div>
    </aside>
  )
}


const SOURCE_URL = 'https://github.com/reallysec/RST-AI-Copilot-for-Zabbix'

export default function LoginPage() {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [isLoading, setIsLoading] = useState(false)
  const lang = useLang()
  const t = useT(loginCopy)
  const tf = useT(feishuCopy)
  // 飞书回调失败时带着 ?feishu_error=<code> 回到这里。
  const [feishuError] = useState(() => feishuErrorFromUrl(window.location.search))
  const [error, setError] = useState<string | null>(null)
  const [feishuLogin, setFeishuLogin] = useState(false)
  const [scanning, setScanning] = useState(false)
  const [resetOpen, setResetOpen] = useState(false)
  const [dark, setDark] = useState(() => resolvedTheme() === 'dark')
  const navigate = useNavigate()
  const location = useLocation()

  useEffect(() => {
    // 错误码读一次就从地址栏拿掉，刷新页面不该再看到同一条错误。
    if (feishuError) window.history.replaceState(null, '', window.location.pathname)
  }, [feishuError])

  useEffect(() => {
    let live = true
    fetchMe()
      .then((me) => { if (live) setFeishuLogin(Boolean(me.feishu?.login)) })
      .catch(() => {})
    return () => { live = false }
  }, [])

  const toggleTheme = () => {
    const next = resolvedTheme(getThemeMode()) === 'dark' ? 'light' : 'dark'
    setThemeMode(next)
    setDark(next === 'dark')
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!username || !password) {
      setError(t('validation'))
      return
    }
    setIsLoading(true)
    setError(null)
    try {
      await login(username, password)
      // Back to whatever the guard interrupted. `from` can only be set by an
      // in-app redirect, but validate it anyway: a value like `//evil.com` is a
      // protocol-relative URL the browser resolves off-site.
      const from = (location.state as { from?: string } | undefined)?.from
      const target = from && from.startsWith('/') && !from.startsWith('//') ? from : '/'
      /* `to` 是运行时拼出来的路径，给不了 TanStack 要的字面量类型；
         合法性上一行已经验过了。 */
      void navigate({ to: target as never, replace: true })
    } catch (err) {
      // The gateway distinguishes wrong-password from rate-limited; showing
      // its message is the difference between "try again" and "wait 5 minutes".
      setError((err instanceof LoginError && err.message) || t('failed'))
    } finally {
      setIsLoading(false)
    }
  }

  const shownError = error ?? (feishuError ? tf(FEISHU_ERROR_KEY[feishuError]) : null)

  return (
    <div className="min-h-svh w-full bg-background lg:grid lg:grid-cols-[minmax(0,560px)_minmax(0,1fr)]">
      <Sidebar />

      <section className="flex min-h-svh min-w-0 flex-col">
        <header className="flex items-center justify-between gap-4 px-6 py-5 sm:px-8">
          {/* 宽屏时字标在左栏里；窄屏左栏隐藏，字标挪到这里。 */}
          <Logo height={24} className="lg:invisible" />
          <div className="flex items-center gap-1">
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label={t('language')}
              className="text-muted-foreground hover:text-foreground"
              onClick={() => setLang(lang === 'zh' ? 'en' : 'zh')}
            >
              <HugeiconsIcon icon={LanguagesIcon} strokeWidth={2} className="size-4" />
            </Button>
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label={dark ? t('themeLight') : t('themeDark')}
              className="text-muted-foreground hover:text-foreground"
              onClick={toggleTheme}
            >
              {/* 同顶栏的一对图标：MoonIcon 太素，一眼看不出是主题开关。 */}
              <HugeiconsIcon icon={dark ? Sun03Icon : MoonStarIcon} strokeWidth={2} className="size-4" />
            </Button>
          </div>
        </header>

        <main className="flex flex-1 flex-col justify-center px-4 py-6 sm:px-8">
          <div className="mx-auto flex w-full max-w-90 flex-col gap-6">
            <div className="flex flex-col items-center gap-3 text-center">
              <ProductMark size={40} />
              <div className="flex flex-col gap-1">
                {/* 同 PageHeader 的标题刻度：登录页是这个产品的第一个「页面标题」，
                    不该比里面任何一页的标题都大、都粗。 */}
                <h1 className="text-xl font-semibold tracking-tight text-balance">
                  {scanning ? tf('scanTitle') : t('title')}
                </h1>
              </div>
            </div>

            {scanning ? (
              <FeishuQrPanel onBack={() => setScanning(false)} />
            ) : (
              <>
                <form className="flex flex-col gap-4" onSubmit={handleSubmit}>
                  <FieldGroup className="gap-3.5">
                    <Field className="gap-2">
                      <FieldLabel htmlFor="username">{t('username')}</FieldLabel>
                      {/* `required` so an empty submit is caught by the browser as
                          well as by the check in handleSubmit. */}
                      <Input
                        id="username"
                        type="text"
                        required
                        autoComplete="username"
                        placeholder="admin"
                        className="bg-background"
                        value={username}
                        onChange={(e) => setUsername(e.target.value)}
                      />
                    </Field>

                    <Field className="gap-2">
                      <div className="flex items-center justify-between gap-3">
                        <FieldLabel htmlFor="password">{t('password')}</FieldLabel>
                        <Button
                          type="button"
                          variant="link"
                          className="h-auto p-0 text-xs font-normal text-muted-foreground hover:text-foreground"
                          onClick={() => setResetOpen(true)}
                        >
                          {t('forgot')}
                        </Button>
                      </div>
                      <InputGroup className="w-full bg-background">
                        <InputGroupInput
                          id="password"
                          type={showPassword ? 'text' : 'password'}
                          required
                          autoComplete="current-password"
                          placeholder="••••••••"
                          value={password}
                          onChange={(e) => setPassword(e.target.value)}
                        />
                        <InputGroupAddon align="inline-end">
                          <InputGroupButton
                            type="button"
                            size="icon-xs"
                            className="text-muted-foreground hover:text-foreground"
                            aria-label={showPassword ? t('hidePassword') : t('showPassword')}
                            aria-pressed={showPassword}
                            onClick={() => setShowPassword((v) => !v)}
                          >
                            <HugeiconsIcon
                              icon={showPassword ? ViewOffSlashIcon : ViewIcon}
                              strokeWidth={2}
                              aria-hidden="true"
                              className="size-4"
                            />
                          </InputGroupButton>
                        </InputGroupAddon>
                      </InputGroup>
                    </Field>
                  </FieldGroup>

                  {shownError && (
                    <Alert variant="destructive" role="alert">
                      <AlertDescription>{shownError}</AlertDescription>
                    </Alert>
                  )}

                  <Button type="submit" className="w-full" disabled={isLoading}>
                    <HugeiconsIcon
                      icon={isLoading ? Loading03Icon : LogInIcon}
                      strokeWidth={2}
                      className={isLoading ? 'size-4 animate-spin' : 'size-4'}
                    />
                    {t('submit')}
                  </Button>
                </form>

                {feishuLogin && (
                  <>
                    <div className="flex items-center gap-3">
                      <Separator className="flex-1" />
                      <span className="text-xs text-muted-foreground">{tf('or')}</span>
                      <Separator className="flex-1" />
                    </div>
                    <Button
                      type="button"
                      variant="outline"
                      className="w-full"
                      onClick={() => { setError(null); setScanning(true) }}
                    >
                      <HugeiconsIcon icon={QrCodeIcon} strokeWidth={2} className="size-4" />
                      {tf('scanButton')}
                    </Button>
                  </>
                )}
              </>
            )}
          </div>
        </main>

        <footer className="flex flex-col items-center gap-6 px-6 py-6 text-xs text-muted-foreground sm:px-8">
          <span className="flex flex-wrap items-center justify-center gap-x-3 gap-y-1">
            <span>Copyright © {new Date().getFullYear()} {COPYRIGHT_HOLDER[lang]}</span>
            {/* AGPL 第 13 条要求经网络使用的人能拿到源码，所以放在登录之前就看得到的地方；
                改过代码再部署的，把 SOURCE_URL 换成自己的仓库。 */}
            <a
              href={SOURCE_URL}
              target="_blank"
              rel="noopener noreferrer"
              className="underline underline-offset-2 transition-colors hover:text-foreground"
            >
              {t('sourceLink')}
            </a>
          </span>
        </footer>
      </section>

      <Dialog open={resetOpen} onOpenChange={setResetOpen}>
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>{t('resetTitle')}</DialogTitle>
          </DialogHeader>
          <div className="flex flex-col gap-3 px-6 pb-6 text-sm leading-relaxed text-muted-foreground">
            {(['resetBody1', 'resetBody2', 'resetBody3', 'resetBody4'] as const).map((k) => (
              <p key={k}>{t(k)}</p>
            ))}
          </div>
        </DialogContent>
      </Dialog>
    </div>
  )
}
