'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import clsx from 'clsx';

const NAV = [
  { href: '/', label: 'Overview', icon: '◉' },
  { href: '/topics', label: 'Topics', icon: '◊' },
  { href: '/brands', label: 'Brands', icon: '◆' },
  { href: '/channels', label: 'Channels', icon: '▤' },
  { href: '/trends', label: 'Trends', icon: '⟁' },
];

export function Sidebar() {
  const pathname = usePathname();

  return (
    <nav className="w-64 h-screen bg-bg-raised border-r border-border flex flex-col fixed left-0 top-0">
      <div className="p-6 border-b border-border">
        <h1 className="text-xl font-display leading-tight">
          India YouTube<br />
          <span className="text-accent">Analytics</span>
        </h1>
        <p className="text-xs text-text-muted mt-2">1,250 channels tracked</p>
      </div>

      <ul className="flex-1 py-4">
        {NAV.map((item) => {
          const active = pathname === item.href;
          return (
            <li key={item.href}>
              <Link
                href={item.href}
                className={clsx(
                  'flex items-center gap-3 px-6 py-3 text-sm transition-colors',
                  active
                    ? 'text-accent border-l-2 border-accent bg-bg-elevated'
                    : 'text-text-muted hover:text-text hover:bg-bg-elevated'
                )}
              >
                <span className="text-lg">{item.icon}</span>
                {item.label}
              </Link>
            </li>
          );
        })}
      </ul>

      <div className="p-6 border-t border-border text-xs text-text-dim">
        v0.1.0
      </div>
    </nav>
  );
}
