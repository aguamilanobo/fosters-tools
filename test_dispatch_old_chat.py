import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
from unittest.mock import patch
from dispatch_chat_draft import prepare_draft
from dispatch_pancake_source import PancakeInbox, SourceUnavailable
import dispatch_prime as prime

PAGE="waba_12345"
CID=PAGE+"_demo"
NOW=datetime(2026,12,10,21,55,tzinfo=timezone.utc)
TAG=11
OLD=NOW-timedelta(days=2)
FRESH=NOW-timedelta(minutes=1)

class OldChatDispatch(unittest.TestCase):
    def meta(self,cid=CID,change=FRESH,action='add'):
        return dict(id=cid,page_id=PAGE,type='INBOX',updated_at=OLD.isoformat(),tags=[dict(id=TAG)],
                    tag_histories=[dict(conversation_id=cid,inserted_at=change.isoformat(),payload=dict(action=action,tag=dict(id=TAG)))])
    def provider(self):
        return PancakeInbox(PAGE,'X'*32)
    def messages(self,body=None,tail=None):
        if body is None:
            body='Nombre: Mateo Prueba\nPedido: 1 Polo negro talle L\nEnvío: Cochabamba - Agencia Centro'
        def msg(i,who,t,dt):
            return dict(id='mock'+str(i),conversation_id=CID,page_id=PAGE,type='INBOX',original_message=t,inserted_at=dt.isoformat(),**{'from':{'id':who}})
        rows=[msg(1,PAGE,body,OLD)]
        if tail:
            rows.append(msg(2,'demo-customer',tail,OLD+timedelta(minutes=1)))
        return dict(success=True,conversation_id=CID,conv_from={'id':'demo-customer'},messages=rows)
    def test_old_chat_found_by_recent_tag_only(self):
        p=self.provider()
        stale=self.meta(CID+'2',OLD)
        with patch.object(p,'_get',return_value={'conversations':[self.meta(),stale]}) as request:
            result=p.find_active_additions(tag_id=TAG,since=NOW-timedelta(hours=23),until=NOW,by_label=True)
            self.assertEqual(result,[(CID,FRESH)])
            self.assertNotIn('since',request.call_args.kwargs)
            self.assertNotIn('until',request.call_args.kwargs)
            self.assertEqual(request.call_args.kwargs['tags'],'11')
    def test_removed_tag_does_not_appear(self):
        p=self.provider()
        with patch.object(p,'_get',return_value={'conversations':[self.meta(action='remove')]}):
            self.assertEqual(p.find_active_additions(tag_id=TAG,since=NOW-timedelta(hours=23),until=NOW,by_label=True),[])
    def test_strict_prefill_for_older_staff_recap(self):
        rows=self.messages()
        d=prepare_draft(PAGE,CID,FRESH,rows,allow_older_recap=True)
        self.assertEqual(d['fields']['nombre'],'Mateo Prueba')
        self.assertIn('Polo',d['fields']['pedido'])
        self.assertFalse(any(prepare_draft(PAGE,CID,FRESH,rows)['fields'].values()))
        self.assertFalse(any(prepare_draft(PAGE,CID,FRESH,rows,previous_dispatch=OLD+timedelta(minutes=1),allow_older_recap=True)['fields'].values()))
    def test_old_cancelled_recap_not_prefilled(self):
        rows=self.messages(tail='Cancelo el pedido')
        self.assertFalse(any(prepare_draft(PAGE,CID,FRESH,rows,allow_older_recap=True)['fields'].values()))
    def test_project_old_chat_once_and_can_reserve_it(self):
        p=self.provider()
        with tempfile.TemporaryDirectory() as folder:
            f=str(Path(folder)/'isolated.sqlite')
            cutoff=NOW-timedelta(hours=10)
            with patch.object(p,'resolve_tag',return_value=TAG), patch.object(p,'_get',return_value={'conversations':[self.meta()]}),patch.object(p,'read_recent_messages',return_value=self.messages()) as read,patch.object(prime,'_utc',return_value=NOW),patch.object(prime,'_last',None),patch.object(prime,'sleep'):
                cfg=(f,PAGE,cutoff,p)
                items=prime._feed(*cfg)['items']
                self.assertEqual(len(items),1)
                id=items[0]['id']
                self.assertEqual(prime._feed(*cfg)['items'][0]['id'],id)
                read.assert_called_once()
                self.assertTrue(prime._reserve(*cfg,{id:items[0]['fields']})['ok'])
    def test_old_lookback_fallback_keeps_recent_feed_working(self):
        p=self.provider()
        with patch.object(p,'resolve_tag',return_value=TAG),patch.object(p,'find_active_additions',side_effect=[SourceUnavailable('cap'),[(CID,FRESH)]]) as scans,patch.object(prime,'_utc',return_value=NOW):
            self.assertEqual(prime._active(PAGE,NOW-timedelta(hours=12),p)[0][0][0],CID)
            self.assertTrue(scans.call_args_list[0].kwargs['by_label'])
            self.assertNotIn('by_label',scans.call_args_list[1].kwargs)
