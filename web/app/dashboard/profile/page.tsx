"use client";

import { useProfile } from "@/hooks/use-digest";
import { ProfileDomainCard } from "@/components/profile-domain-card";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Database } from "lucide-react";

export default function ProfilePage() {
  const { data, error, isLoading } = useProfile();

  if (error) {
    return (
      <div className="space-y-8">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Profile</h1>
        </div>
        <div className="rounded-lg border border-destructive/50 bg-destructive/10 p-4 text-sm text-destructive-foreground">
          Could not load profile. Is the API running on localhost:8000?
        </div>
      </div>
    );
  }

  if (isLoading || !data) {
    return (
      <div className="space-y-8">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Profile</h1>
        </div>
        <div className="grid gap-6 md:grid-cols-2">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-48 w-full" />
          ))}
        </div>
      </div>
    );
  }

  const { profile, chunk_count } = data;

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">{profile.name}</h1>
        <p className="text-muted-foreground">{profile.summary}</p>
      </div>

      {/* Vector Store Info */}
      <Card>
        <CardContent className="flex items-center gap-3 p-4">
          <Database className="h-5 w-5 text-muted-foreground" />
          <div>
            <p className="text-sm font-medium">Profile Vector Store</p>
            <p className="text-xs text-muted-foreground">{chunk_count} chunks indexed for semantic search</p>
          </div>
        </CardContent>
      </Card>

      {/* Domain Cards */}
      <div className="grid gap-6 md:grid-cols-2">
        {Object.entries(profile.domains).map(([name, domain]) => (
          <ProfileDomainCard key={name} name={name} domain={domain} />
        ))}
      </div>

      {/* Interest Tags */}
      <Card>
        <CardHeader>
          <CardTitle>Interest Tags</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div>
            <h4 className="mb-2 text-sm font-medium text-muted-foreground">High Interest</h4>
            <div className="flex flex-wrap gap-1.5">
              {profile.interest_tags.high.map((tag) => (
                <Badge key={tag}>{tag}</Badge>
              ))}
            </div>
          </div>
          <div>
            <h4 className="mb-2 text-sm font-medium text-muted-foreground">Low Interest</h4>
            <div className="flex flex-wrap gap-1.5">
              {profile.interest_tags.low.map((tag) => (
                <Badge key={tag} variant="secondary">{tag}</Badge>
              ))}
            </div>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
