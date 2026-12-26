// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
/*
 * 登录页左栏的背景：一张淡网格，几个格子慢慢明暗，像监控大屏上的设备灯。
 * 全靠 CSS，不占脚本；系统设了「减少动态效果」时格子保持不动。
 */
const CELL = 40

/* [列, 行, 延迟秒]。位置写死，每次打开都一样。 */
const LIT: ReadonlyArray<readonly [number, number, number]> = [
  [2, 4, 0], [9, 3, 1.6], [5, 7, 0.8], [11, 9, 2.4], [3, 12, 1.2], [8, 14, 0.4], [12, 17, 2], [6, 19, 2.8],
]

export function LoginBackdrop() {
  return (
    <div
      aria-hidden="true"
      className="pointer-events-none absolute inset-0 text-foreground mask-[radial-gradient(ellipse_at_center,black_20%,transparent_75%)]"
    >
      <div
        className="absolute inset-0 opacity-[0.05]"
        style={{
          backgroundImage:
            'linear-gradient(to right, currentColor 1px, transparent 1px), linear-gradient(to bottom, currentColor 1px, transparent 1px)',
          backgroundSize: `${CELL}px ${CELL}px`,
        }}
      />
      {LIT.map(([col, row, delay]) => (
        <span key={`${col}-${row}`} className="absolute opacity-[0.07]" style={{ left: col * CELL + 1, top: row * CELL + 1 }}>
          <span
            className="block animate-pulse bg-current motion-reduce:animate-none"
            style={{ width: CELL - 1, height: CELL - 1, animationDuration: '4s', animationDelay: `${delay}s` }}
          />
        </span>
      ))}
    </div>
  )
}
