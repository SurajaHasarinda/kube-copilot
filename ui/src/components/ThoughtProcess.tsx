import React from 'react';
import { Brain, ChevronRight, CircleCheck, Loader2, Sparkles, Wrench } from 'lucide-react';
import { ThoughtStep } from '../types';

const TOOL_LABELS: Record<string, string> = {
    list_resources: 'Listing resources',
    get_pod_logs: 'Reading pod logs',
    describe_resource: 'Describing resource',
    read_resource_yaml: 'Reading YAML config',
    restart_deployment: 'Restarting deployment',
    scale_deployment: 'Scaling deployment',
    edit_resource_yaml: 'Editing resource',
    get_cluster_anomaly: 'Fetching anomaly details',
    find_resource: 'Searching cluster',
};

const formatToolLabel = (tool: string) => TOOL_LABELS[tool] || tool.replace(/_/g, ' ');

const formatArgs = (args: Record<string, any>): string => {
    const parts: string[] = [];
    if (args.namespace) parts.push(args.namespace);
    if (args.resource_type) parts.push(args.resource_type);
    if (args.name || args.pod_name || args.deployment_name)
        parts.push(args.name || args.pod_name || args.deployment_name);
    if (args.replicas !== undefined) parts.push(`replicas=${args.replicas}`);
    return parts.length > 0 ? parts.join(' / ') : '';
};

const StepIcon: React.FC<{ className: string; children: React.ReactNode }> = ({ className, children }) => (
    <div className={`mt-0.5 shrink-0 w-5 h-5 rounded-full flex items-center justify-center ${className}`}>{children}</div>
);

const Step: React.FC<{ step: ThoughtStep; active: boolean }> = ({ step, active }) => {
    if (step.step === 'thinking') {
        return (
            <div className="flex items-start gap-2.5 animate-fade-in">
                <StepIcon className={active ? 'bg-brand/20 text-brand' : 'bg-slate-700/50 text-slate-500'}>
                    <Brain size={12} className={active ? 'animate-pulse' : ''} />
                </StepIcon>
                <p className={`text-sm whitespace-pre-wrap break-words max-h-48 overflow-y-auto custom-scrollbar ${active ? 'text-slate-300' : 'text-slate-400'}`}>
                    {step.content}
                </p>
            </div>
        );
    }

    if (step.step === 'tool_call') {
        const argsStr = step.args ? formatArgs(step.args) : '';
        return (
            <div className="flex items-start gap-2.5 animate-fade-in">
                <StepIcon className={active ? 'bg-amber-500/20 text-amber-400' : 'bg-slate-700/50 text-slate-500'}>
                    <Wrench size={12} className={active ? 'animate-pulse' : ''} />
                </StepIcon>
                <div className="flex flex-col">
                    <span className={`text-sm font-medium ${active ? 'text-amber-300' : 'text-slate-400'}`}>
                        {formatToolLabel(step.tool || '')}
                    </span>
                    {argsStr && <span className="text-xs text-slate-500 font-mono mt-0.5">{argsStr}</span>}
                </div>
            </div>
        );
    }

    if (step.step === 'tool_result') {
        return (
            <div className="flex items-start gap-2.5 animate-fade-in">
                <StepIcon className="bg-emerald-500/20 text-emerald-400">
                    <CircleCheck size={12} />
                </StepIcon>
                <div className="flex flex-col min-w-0 flex-1">
                    <span className="text-sm text-emerald-400">{formatToolLabel(step.tool || '')} — done</span>
                    {step.content && (
                        <span className="text-xs text-slate-500 font-mono mt-0.5 truncate max-w-full" title={step.content}>
                            {step.content.length > 120 ? step.content.slice(0, 120) + '…' : step.content}
                        </span>
                    )}
                </div>
            </div>
        );
    }

    return (
        <div className="flex items-start gap-2.5 animate-fade-in">
            <StepIcon className="bg-brand/20 text-brand">
                <Sparkles size={12} />
            </StepIcon>
            <span className="text-sm text-brand">{step.content}</span>
        </div>
    );
};

interface ThoughtProcessProps {
    steps: ThoughtStep[];
    running: boolean;
    durationMs?: number;
}

const ThoughtProcess: React.FC<ThoughtProcessProps> = ({ steps, running, durationMs }) => {
    if (!running && steps.length === 0) return null;

    const count = steps.filter(s => s.step !== 'done').length;
    const seconds = durationMs ? ` · ${Math.max(1, Math.round(durationMs / 1000))}s` : '';
    const summary = running ? 'Working…' : `Thought process · ${count} step${count === 1 ? '' : 's'}${seconds}`;

    return (
        <details open={running} className="group">
            <summary className="cursor-pointer list-none flex items-center gap-2 select-none text-xs font-semibold text-slate-400 hover:text-slate-200 uppercase tracking-wider [&::-webkit-details-marker]:hidden">
                {running
                    ? <Loader2 size={14} className="text-brand animate-spin" />
                    : <ChevronRight size={14} className="transform group-open:rotate-90 transition-transform duration-200" />}
                {summary}
            </summary>
            <div className="mt-3 pl-3 border-l-2 border-slate-700/50 flex flex-col gap-2.5">
                {steps.length === 0 && (
                    <div className="flex items-center gap-2.5">
                        <StepIcon className="bg-brand/20 text-brand">
                            <Brain size={12} className="animate-pulse" />
                        </StepIcon>
                        <span className="text-sm text-slate-400">Thinking…</span>
                    </div>
                )}
                {steps.map((step, i) => (
                    <Step key={i} step={step} active={running && i === steps.length - 1} />
                ))}
            </div>
        </details>
    );
};

export default ThoughtProcess;
