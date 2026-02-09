"use client";

import { ProcessForm } from "@/components/process-form";

export default function UploadPage() {
  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Upload</h1>
        <p className="text-muted-foreground">
          Process a URL or paste text through the full pipeline: extract, summarize, score, and save.
        </p>
      </div>

      <div className="max-w-lg">
        <ProcessForm />
      </div>
    </div>
  );
}
