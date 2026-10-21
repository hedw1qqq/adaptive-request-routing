"""Required native timing bound: numeric feasibility, never proof of clock accuracy."""
from scripts.validate_contracts import require

PILOT_BLOCKS={1001,1002,1003}
MAX_SAFE_NS=2**53-1


def _ns(value):
    return type(value) is int and 0<=value<=MAX_SAFE_NS


def native_precision_requirement(error_bound_ns,pilot_references=None):
    require(error_bound_ns is None or _ns(error_bound_ns),'native bound requires nonnegative integer ns or null')
    result=dict(schema_version=1,protocol_version=2,kind='native_precision_requirement',scope='calculation_only',
        research_results=False,precision_evidence_verified=False,h2_eligible=False,error_bound_ns=error_bound_ns,
        pilot_blocks=sorted(PILOT_BLOCKS),pilot_min_ns=None,required_max_error_ns=None,criterion_satisfied=None,null_reason=None)
    if pilot_references is None:
        result['null_reason']='pilot_references_missing';return result
    require(isinstance(pilot_references,dict) and set(pilot_references)=={'dae','no_age'},'matched DAE/no_age references required')
    complete=True;mins={}
    for name,values in pilot_references.items():
        require(isinstance(values,dict) and all(type(k) is int for k in values) and set(values)<=PILOT_BLOCKS,
                'foreign pilot block reference')
        require(all(v is None or _ns(v) for v in values.values()),'pilot references require nonnegative integer ns or null')
        valid=set(values)==PILOT_BLOCKS and all(v is not None and v>0 for v in values.values())
        complete=complete and valid;mins[name]=min(values.values()) if valid else None
    result['pilot_min_ns']=mins
    if not complete:
        result['null_reason']='missing_or_nonpositive_pilot_reference';return result
    reference=min(mins.values())
    result['required_max_error_ns']=min(50000,reference/200)
    if error_bound_ns is None: result['null_reason']='native_error_bound_unknown'
    else: result['criterion_satisfied']=error_bound_ns<=50000 and error_bound_ns*200<=reference
    return result
