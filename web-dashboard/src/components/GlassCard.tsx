import type { ReactNode } from 'react';

interface GlassCardProps {
  title?: string;
  subtitle?: string;
  className?: string;
  children: ReactNode;
  action?: ReactNode;
}

export function GlassCard({
  title,
  subtitle,
  className = '',
  children,
  action,
}: GlassCardProps) {
  return (
    <section className={`glass rounded-xl p-4 md:p-5 ${className}`}>
      {(title || action) && (
        <header className="mb-4 flex items-start justify-between gap-3">
          <div>
            {title && (
              <h3 className="text-sm font-semibold tracking-wide text-slate-100">
                {title}
              </h3>
            )}
            {subtitle && (
              <p className="mt-0.5 text-xs text-slate-400">{subtitle}</p>
            )}
          </div>
          {action}
        </header>
      )}
      {children}
    </section>
  );
}