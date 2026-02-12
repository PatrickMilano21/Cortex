"use client";

import { useState } from "react";
import Link from "next/link";
import { useProcessItem } from "@/hooks/use-digest";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ScoreBadge } from "@/components/score-badge";
import { PriorityBadge } from "@/components/priority-badge";
import { Loader2, CheckCircle2, AlertCircle, Bot } from "lucide-react";
import { SendToAgentDialog } from "@/components/send-to-agent-dialog";
import type { ProcessResponse } from "@/lib/types";

export function ProcessForm() {
  const [url, setUrl] = useState("");
  const [text, setText] = useState("");
  const { trigger, isMutating } = useProcessItem();
  const [result, setResult] = useState<ProcessResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [agentDialogOpen, setAgentDialogOpen] = useState(false);

  const handleSubmitUrl = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setResult(null);
    try {
      const res = await trigger({ url: url.trim() });
      if (res) setResult(res);
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const handleSubmitText = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setResult(null);
    try {
      const res = await trigger({ text: text.trim() });
      if (res) setResult(res);
    } catch (err) {
      setError((err as Error).message);
    }
  };

  return (
    <div className="space-y-6">
      <Tabs defaultValue="url" className="w-full">
        <TabsList>
          <TabsTrigger value="url">URL</TabsTrigger>
          <TabsTrigger value="text">Text</TabsTrigger>
        </TabsList>

        <TabsContent value="url">
          <form onSubmit={handleSubmitUrl} className="space-y-4">
            <Input
              placeholder="https://example.com/article..."
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              disabled={isMutating}
            />
            <Button type="submit" disabled={isMutating || !url.trim()}>
              {isMutating ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Processing...
                </>
              ) : (
                "Process URL"
              )}
            </Button>
          </form>
        </TabsContent>

        <TabsContent value="text">
          <form onSubmit={handleSubmitText} className="space-y-4">
            <Textarea
              placeholder="Paste text content to analyze..."
              rows={6}
              value={text}
              onChange={(e) => setText(e.target.value)}
              disabled={isMutating}
            />
            <Button type="submit" disabled={isMutating || !text.trim()}>
              {isMutating ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Processing...
                </>
              ) : (
                "Process Text"
              )}
            </Button>
          </form>
        </TabsContent>
      </Tabs>

      {isMutating && (
        <Card className="border-blue-500/30 bg-blue-500/5">
          <CardContent className="flex items-center gap-3 p-4">
            <Loader2 className="h-5 w-5 animate-spin text-blue-400" />
            <div>
              <p className="text-sm font-medium">Processing through pipeline...</p>
              <p className="text-xs text-muted-foreground">Extract, summarize, score relevance, analyze connections (10-30s)</p>
            </div>
          </CardContent>
        </Card>
      )}

      {error && (
        <Card className="border-destructive/50 bg-destructive/5">
          <CardContent className="flex items-center gap-3 p-4">
            <AlertCircle className="h-5 w-5 shrink-0 text-destructive-foreground" />
            <div>
              <p className="text-sm font-medium">Processing failed</p>
              <p className="text-xs text-muted-foreground">{error}</p>
            </div>
          </CardContent>
        </Card>
      )}

      {result && (
        <Card className="border-emerald-500/30 bg-emerald-500/5">
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2 text-base">
              <CheckCircle2 className="h-5 w-5 text-emerald-400" />
              Successfully Processed
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <p className="font-medium">{result.title}</p>
            <div className="flex items-center gap-2">
              <ScoreBadge score={result.relevance_score} />
              <PriorityBadge priority={result.relevance_priority} />
              <span className="text-xs text-muted-foreground">${result.cost.toFixed(4)}</span>
            </div>
            <div className="flex items-center gap-3">
              <Link
                href={`/dashboard/browse?selected=${result.id}`}
                className="inline-block text-sm text-primary hover:underline"
              >
                View in Browse →
              </Link>
              <Button
                variant="outline"
                size="sm"
                className="gap-1"
                onClick={() => setAgentDialogOpen(true)}
              >
                <Bot className="h-3.5 w-3.5" />
                Send to Agent 2
              </Button>
            </div>
            <SendToAgentDialog
              itemId={result.id}
              itemTitle={result.title}
              open={agentDialogOpen}
              onOpenChange={setAgentDialogOpen}
            />
          </CardContent>
        </Card>
      )}
    </div>
  );
}
