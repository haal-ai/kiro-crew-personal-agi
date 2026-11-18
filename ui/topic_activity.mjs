export function topicActivity(topic,questions=[]){
  const dates=[topic.updated,topic.created,topic.reviewed_on,...(topic.runs||[]).map(r=>r.updated),...questions.filter(q=>q.subject_id===topic.id).map(q=>q.created)];
  return Math.max(0,...dates.map(value=>Date.parse(value)).filter(Number.isFinite));
}
export function topicColumns(topics,questions=[],now=new Date()){
  const today=new Date(now.getFullYear(),now.getMonth(),now.getDate());
  const week=new Date(today);week.setDate(today.getDate()-((today.getDay()+6)%7));
  const month=new Date(now.getFullYear(),now.getMonth(),1);
  const columns=['Today','This week','This month','Earlier'].map(label=>({label,topics:[]}));
  for(const topic of topics.filter(t=>!t.archived)){
    const activity=topicActivity(topic,questions),index=activity>=+today?0:activity>=+week?1:activity>=+month?2:3;
    columns[index].topics.push({...topic,activity});
  }
  for(const column of columns)column.topics.sort((a,b)=>b.activity-a.activity||a.title.localeCompare(b.title));
  return columns;
}
