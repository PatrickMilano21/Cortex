"use client";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";

interface ProfileDomainCardProps {
  name: string;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  domain: Record<string, any>;
}

export function ProfileDomainCard({ name, domain }: ProfileDomainCardProps) {
  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="capitalize">{name}</CardTitle>
        <p className="text-sm text-muted-foreground">{domain.description}</p>
      </CardHeader>
      <CardContent className="space-y-4 text-sm">
        {/* Active Projects (engineering domain) */}
        {Array.isArray(domain.active_projects) && (
          <div>
            <h4 className="mb-2 font-medium text-muted-foreground">Active Projects</h4>
            <div className="space-y-2">
              {domain.active_projects.map((p: { name: string; status: string; description: string; tech_stack?: string[] }) => (
                <div key={p.name} className="rounded-md border p-2">
                  <div className="flex items-center gap-2">
                    <span className="font-medium">{p.name}</span>
                    <Badge variant="outline" className="text-xs">{p.status}</Badge>
                  </div>
                  <p className="text-xs text-muted-foreground">{p.description}</p>
                  {p.tech_stack && (
                    <div className="mt-1 flex flex-wrap gap-1">
                      {p.tech_stack.map((t: string) => (
                        <Badge key={t} variant="secondary" className="text-xs">{t}</Badge>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Skills */}
        {Array.isArray(domain.skills) && (
          <div>
            <h4 className="mb-1 font-medium text-muted-foreground">Skills</h4>
            <div className="flex flex-wrap gap-1">
              {domain.skills.map((s: string) => (
                <Badge key={s} variant="secondary" className="text-xs">{s}</Badge>
              ))}
            </div>
          </div>
        )}

        {/* Strategies (trading domain) */}
        {Array.isArray(domain.strategies) && (
          <div>
            <h4 className="mb-1 font-medium text-muted-foreground">Strategies</h4>
            <ul className="list-disc pl-4 text-xs text-muted-foreground">
              {domain.strategies.map((s: string) => <li key={s}>{s}</li>)}
            </ul>
          </div>
        )}

        {/* Key Themes (trading domain) */}
        {Array.isArray(domain.key_themes) && (
          <div>
            <h4 className="mb-1 font-medium text-muted-foreground">Key Themes</h4>
            {domain.key_themes.map((t: { name: string; description: string; tickers?: string[] }) => (
              <div key={t.name} className="rounded-md border p-2">
                <span className="font-medium">{t.name}</span>
                <p className="text-xs text-muted-foreground">{t.description}</p>
                {t.tickers && (
                  <div className="mt-1 flex flex-wrap gap-1">
                    {t.tickers.map((tk: string) => (
                      <Badge key={tk} variant="outline" className="text-xs font-mono">{tk}</Badge>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}

        {/* Experience (trading domain) */}
        {typeof domain.experience === "string" && (
          <p className="text-xs text-muted-foreground">{domain.experience}</p>
        )}

        {/* Current Role (career domain) */}
        {domain.current_role && (
          <div>
            <h4 className="mb-1 font-medium text-muted-foreground">Current Role</h4>
            <p>{domain.current_role.title} @ {domain.current_role.company}</p>
            <p className="text-xs text-muted-foreground">{domain.current_role.period}</p>
          </div>
        )}

        {/* Target Roles (career domain) */}
        {Array.isArray(domain.target_roles) && (
          <div>
            <h4 className="mb-1 font-medium text-muted-foreground">Target Roles</h4>
            <ul className="list-disc pl-4 text-xs text-muted-foreground">
              {domain.target_roles.map((r: { tier: number; role?: string; role_type?: string; company?: string; companies?: string[] }, i: number) => (
                <li key={i}>
                  T{r.tier}: {r.role || r.role_type}
                  {r.company && ` @ ${r.company}`}
                  {r.companies && ` (${r.companies.join(", ")})`}
                </li>
              ))}
            </ul>
          </div>
        )}

        {/* Learning topics */}
        {Array.isArray(domain.topics) && (
          <div>
            <h4 className="mb-1 font-medium text-muted-foreground">Topics</h4>
            <ul className="list-disc pl-4 text-xs text-muted-foreground">
              {domain.topics.map((t: string) => <li key={t}>{t}</li>)}
            </ul>
          </div>
        )}

        {/* Positioning (career domain) */}
        {typeof domain.positioning === "string" && (
          <div className="rounded-md border bg-muted/30 p-2 text-xs italic text-muted-foreground">
            {domain.positioning}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
