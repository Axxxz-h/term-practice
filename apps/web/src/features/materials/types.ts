export interface MaterialCoverage {
  total_units: number;
  parsed_units: number;
  needs_confirmation_units: number;
  failed_units: number;
  percent: number;
}

export interface Material {
  id: string;
  course_id: string;
  original_name: string;
  format: string;
  version: number;
  is_current: boolean;
  size_bytes: number;
  status: "queued" | "processing" | "completed" | "partial" | "failed" | "canceled";
  created_at: number;
  coverage: MaterialCoverage;
  needs_model_consent?: boolean;
}

export interface OcrMetadata {
  engine?: string;
  images?: number;
  recognized_images?: number;
  failed_images?: number;
  lines?: number;
  avg_score?: number;
  full_page?: boolean;
}

export interface SourceLocation {
  page?: number;
  char_start?: number;
  char_end?: number;
  slide?: number;
  title?: string;
  heading_path?: string[];
  paragraph?: number;
  table?: number;
  row?: number;
  cell?: number;
  image?: boolean;
  ocr?: OcrMetadata;
}

export interface SourceChunk {
  id: string;
  unit_key: string;
  chunk_index: number;
  text: string;
  status: "parsed" | "needs_confirmation" | "failed" | "transcribed";
  location: SourceLocation;
  error_codes: string[];
  user_transcription: string | null;
}

export interface MaterialDetail extends Material {
  gaps: SourceChunk[];
  source_chunks: SourceChunk[];
  source_chunk_offset: number;
  source_chunk_limit: number;
}
